export HOMEBREW_NO_ASK=1
# Suppress "run brew ..." hints printed after each install
export HOMEBREW_NO_ENV_HINTS=1

# Usage: _wait_key keys
# Waits for a key from the keys list without enter and sets $key to it
_wait_key() {
  tty_state=$(stty -g)
  # Otherwise Ctrl-C leaves the terminal without echo
  trap 'stty "$tty_state"; exit 130' HUP INT TERM
  stty -icanon -echo min 1
  while :; do
    key=$(dd bs=1 count=1 2>/dev/null)
    case "$1" in
      *"$key"*) [ -n "$key" ] && break ;;
    esac
  done
  stty "$tty_state"
  trap - HUP INT TERM
}

# Usage: _press_space message
_press_space() {
  echo "$1"
  _wait_key " "
}

# Sets $use_* to 1 for the selected components and to "" for the rest
_select_components() {
  use_passwords=1
  use_tailscale=1
  use_couchdb=1
  use_etcd=1
  use_anki=1
  use_telemost=
  use_steam=
  use_sketch=
  echo "Select what to set up: number to toggle, space to continue"
  while :; do
    printf '  1 [%1s] Load passwords\n' "${use_passwords:+x}"
    printf '  2 [%1s] Tailscale (with screen sharing)\n' "${use_tailscale:+x}"
    printf '  3 [%1s] CouchDB (sync needs Tailscale)\n' "${use_couchdb:+x}"
    printf '  4 [%1s] etcd (adds to cluster)\n' "${use_etcd:+x}"
    printf '  5 [%1s] Anki\n' "${use_anki:+x}"
    printf '  6 [%1s] Telemost\n' "${use_telemost:+x}"
    printf '  7 [%1s] Steam\n' "${use_steam:+x}"
    printf '  8 [%1s] Sketch\n' "${use_sketch:+x}"
    _wait_key "12345678 "
    case "$key" in
      1) use_passwords=$([ -n "$use_passwords" ] || echo 1) ;;
      2) use_tailscale=$([ -n "$use_tailscale" ] || echo 1) ;;
      3) use_couchdb=$([ -n "$use_couchdb" ] || echo 1) ;;
      4) use_etcd=$([ -n "$use_etcd" ] || echo 1) ;;
      5) use_anki=$([ -n "$use_anki" ] || echo 1) ;;
      6) use_telemost=$([ -n "$use_telemost" ] || echo 1) ;;
      7) use_steam=$([ -n "$use_steam" ] || echo 1) ;;
      8) use_sketch=$([ -n "$use_sketch" ] || echo 1) ;;
      *) break ;;
    esac
    # Back to the first item to redraw the list in place
    printf '\033[8A'
  done
  # A previous run may have saved the password
  if [ -n "$use_couchdb" ] && [ -z "$use_passwords" ] \
    && ! grep -q '^export COUCHDB_PASSWORD=.' ~/.env 2>/dev/null
  then
    echo "⚠️ Skipping CouchDB: its password is not loaded"
    use_couchdb=
  fi
  if [ -n "$use_etcd" ] && [ -z "$use_passwords" ] \
    && ! grep -q '^export ETCD_PASSWORD=.' ~/.env 2>/dev/null
  then
    echo "⚠️ Skipping etcd: its password is not loaded"
    use_etcd=
  fi
}

# Usage: _merge_dir src dst
# Moves entries missing in dst, leaves conflicting ones in src
_merge_dir() {
  for entry in "$1"/* "$1"/.[!.]* "$1"/..?*; do
    [ -e "$entry" ] || [ -L "$entry" ] || continue
    target="$2/${entry##*/}"
    if ! [ -e "$target" ] && ! [ -L "$target" ]; then
      mv "$entry" "$target" || return 1
    elif [ -d "$entry" ] && ! [ -L "$entry" ] \
      && [ -d "$target" ] && ! [ -L "$target" ]; then
      _merge_dir "$entry" "$target" || return 1
    fi
  done
  # Fails if conflicting entries are left
  rmdir "$1" 2>/dev/null || true
}

# Usage: _link_dir src link
# Symlinks link to src, keeping data of a real dir found in place of the link:
# it is merged into src, entries that src already has stay in a backup.
_link_dir() {
  if [ -d "$2" ] && ! [ -L "$2" ]; then
    backup="$2.backup-$(date +%Y%m%d%H%M%S)"
    if ! mv "$2" "$backup"; then
      echo "❌ Failed to back up '$2', aborting" >&2
      exit 1
    fi
    if ! _merge_dir "$backup" "$1"; then
      echo "❌ Failed to move '$backup' to '$1', aborting" >&2
      exit 1
    fi
    if [ -e "$backup" ]; then
      echo "⚠️ '$1' already has some files of '$2', kept in '$backup'" >&2
    fi
  fi
  # 'ln -fs' over a symlink to a dir would create the link inside that dir.
  rm -f "$2"
  if ! ln -s "$1" "$2"; then
    echo "❌ Failed to link '$2', aborting" >&2
    exit 1
  fi
}

# Wox runs under a crash supervisor that relaunches a child killed by signal
_wox_quit() {
  if ! pgrep -x wox >/dev/null; then
    return 0
  fi
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application "Wox" to quit' \
    -e 'end ignoring'
  i=0
  while pgrep -x wox >/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Wox did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

_wox_db_ready() {
  [ -e "$1" ] || return 1
  tables=$(sqlite3 "$1" "select name from sqlite_master where type='table'
    and name in ('wox_settings','plugin_settings');" 2>/dev/null | wc -l)
  [ "$tables" -eq 2 ]
}

_configure_wox() {
  _press_space "Press space and confirm Wox start"
  # Wox writes '~/Library/LaunchAgents/com.github.wox.plist' to autostart but
  # does not create the directory, missing on a fresh macOS account: without
  # it Wox reconciles the autostart setting back to "off" after the import
  mkdir -p "$HOME/Library/LaunchAgents"
  db="$HOME/.wox/wox-user/wox.db"
  if ! _wox_db_ready "$db"; then
    open -a Wox
    i=0
    while ! _wox_db_ready "$db"; do
      if [ $i -ge 200 ]; then
        echo "❌ Wox did not create the schema in '$db', aborting" >&2
        exit 1
      fi
      sleep 0.2
      i=$((i+1))
    done
  fi
  # A running Wox keeps settings in memory and writes them back on exit,
  # silently discarding the import
  _wox_quit
  if ! sqlite3 "$db" < "$HOME/dotfiles/wox-settings.sql"; then
    echo "❌ Failed to import '$HOME/dotfiles/wox-settings.sql', aborting" >&2
    exit 1
  fi
  echo "Wox configured"
}

# Install packages one by one: a failure then names the package and stops
# the script instead of being lost in the output of a long brew install.
_brew_install() {
  opts=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --*) opts="$opts $1"; shift ;;
      *) break ;;
    esac
  done
  for pkg in "$@"; do
    # Tap-qualified names like "user/formula/pkg" are listed by the last part
    name="${pkg##*/}"
    if brew list --formula --versions "$name" > /dev/null 2>&1 \
      || brew list --cask --versions "$name" > /dev/null 2>&1; then
      echo "$name already installed"
      continue
    fi
    # An app installed without brew is not listed above, and brew refuses to
    # overwrite it: "--adopt" takes it over instead. Ignored for formulae.
    if ! brew install --adopt $opts "$pkg"; then
      echo "❌ Failed to install $pkg, aborting" >&2
      exit 1
    fi
  done
}

_brew_install_packages() {
  set --
  while IFS= read -r pkg; do
    set -- "$@" "$pkg"
  done <<'EOF'
mas
keepassxc
karabiner-elements
hammerspoon
visual-studio-code
font-jetbrains-mono-nerd-font
google-chrome
obs
iterm2
gimp
brave-browser
the_silver_searcher
michaeldfallen/formula/git-radar
lsd
eza
bat
diff-so-fancy
uv
notunes
chatgpt
claude
slack
whatsapp
discord
elgato-control-center
mimestream
vlc
transmission
zoom
notion
notion-calendar
eqmac
zsh-autosuggestions
zsh-syntax-highlighting
wox
linearmouse
llm
mactop
linear-linear
mise
fzf
claude-code
codex
antigravity-cli
ollama
libreoffice
gh
glab
yq
glow
protobuf
protoc-gen-go
lexfrei/tap/mcp-tg
EOF
  _brew_install "$@"
}

# macOS does not register fonts carrying the quarantine attribute that brew
# casks set, so they are missing from font pickers. Homebrew dropped its
# "--no-quarantine" option. fontd caches the font list and respawns on its own.
_unquarantine_fonts() {
  for font in "$HOME/Library/Fonts/"*; do
    if xattr -p com.apple.quarantine "$font" >/dev/null 2>&1; then
      if ! xattr -d com.apple.quarantine "$font"; then
        echo "❌ Failed to unquarantine '$font', aborting" >&2
        exit 1
      fi
    fi
  done
  killall fontd 2>/dev/null || true
  echo "Fonts unquarantined"
}

# Homebrew dropped the cask: recent macOS refuses to run the unsigned app
# installed by it. Hardcoded aarch64 build from
# sourceforge.net/p/doublecmd/wiki/Download
_install_doublecmd() {
  if [ -e "/Applications/Double Commander.app" ]; then
    echo "Double Commander already installed"
    return 0
  fi
  ver="1.2.12"
  dmg="doublecmd-$ver.cocoa.aarch64.dmg"
  url="https://sourceforge.net/projects/doublecmd/files/Double%20Commander"
  url="$url/v$ver/$dmg/download"
  echo "Downloading Double Commander $ver..."
  if ! curl -LSs -o "./$dmg" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    exit 1
  fi
  if ! hdiutil attach "./$dmg" -nobrowse 1>/dev/null; then
    echo "❌ Failed to mount './$dmg', aborting" >&2
    rm "./$dmg"
    exit 1
  fi
  echo "Installing Double Commander..."
  cp -R "/Volumes/Double Commander/Double Commander.app" /Applications/
  ret=$?
  hdiutil detach "/Volumes/Double Commander" 1>/dev/null
  rm "./$dmg"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to copy Double Commander into /Applications, aborting" >&2
    exit 1
  fi
}

_install_hey() {
  if [ -e /Applications/HEY.app ]; then
    echo "HEY.com already installed"
    return 0
  fi
  dmg="HEY-arm64.dmg"
  url="https://www.hey.com/desktop/$dmg"
  echo "Downloading HEY.com client..."
  # Without -f curl happily saves an HTTP error page as the .dmg
  if ! curl -fLSs -o "./$dmg" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    exit 1
  fi
  # Volume name carries the version, so take it from the mount output
  vol=$(hdiutil attach "./$dmg" -nobrowse | grep -o '/Volumes/.*' | tail -1)
  if [ -z "$vol" ]; then
    echo "❌ Failed to mount './$dmg', aborting" >&2
    rm "./$dmg"
    exit 1
  fi
  echo "Installing HEY.com..."
  cp -R "$vol/HEY.app" /Applications/
  ret=$?
  hdiutil detach "$vol" 1>/dev/null
  rm "./$dmg"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to copy HEY.app into /Applications, aborting" >&2
    exit 1
  fi
}

_install_telegram() {
  if [ -e /Applications/Telegram.app ]; then
    echo "Telegram already installed"
    return 0
  fi
  dmg="telegram.dmg"
  # Redirects to the latest versioned .dmg
  url="https://telegram.org/dl/desktop/mac"
  echo "Downloading Telegram client..."
  if ! curl -fLSs -o "./$dmg" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    exit 1
  fi
  vol=$(hdiutil attach "./$dmg" -nobrowse | grep -o '/Volumes/.*' | tail -1)
  if [ -z "$vol" ]; then
    echo "❌ Failed to mount './$dmg', aborting" >&2
    rm "./$dmg"
    exit 1
  fi
  echo "Installing Telegram..."
  cp -R "$vol/Telegram.app" /Applications/
  ret=$?
  hdiutil detach "$vol" 1>/dev/null
  rm "./$dmg"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to copy Telegram.app into /Applications, aborting" >&2
    exit 1
  fi
}

# Hardcoded release from github.com/flameshot-org/flameshot/releases
_install_flameshot() {
  if [ -e /Applications/Flameshot.app ]; then
    echo "Flameshot already installed"
    return 0
  fi
  ver="14.0.0"
  if [ "$(uname -m)" = "arm64" ]; then
    dmg="Flameshot-14.0-macos-arm64.dmg"
  else
    dmg="Flameshot-14.0-macos-intel.dmg"
  fi
  url="https://github.com/flameshot-org/flameshot/releases/download"
  url="$url/v$ver/$dmg"
  echo "Downloading Flameshot $ver..."
  if ! curl -fLSs -o "./$dmg" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    exit 1
  fi
  vol=$(hdiutil attach "./$dmg" -nobrowse | grep -o '/Volumes/.*' | tail -1)
  if [ -z "$vol" ]; then
    echo "❌ Failed to mount './$dmg', aborting" >&2
    rm "./$dmg"
    exit 1
  fi
  echo "Installing Flameshot..."
  cp -R "$vol/Flameshot.app" /Applications/
  ret=$?
  hdiutil detach "$vol" 1>/dev/null
  rm "./$dmg"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to copy Flameshot.app into /Applications, aborting" >&2
    exit 1
  fi
}

_login_items() {
  target='tell application "System Events"'
  osascript -e "$target to get the name of every login item" 2>/dev/null
}

# The first Apple Event to System Events raises the "control System Events"
# TCC dialog, and the event itself gives up after two minutes: unattended, the
# dialog goes unnoticed and the login item calls later in the script fail.
_request_automation_access() {
  if [ -n "$use_passwords" ]; then
    echo "For non-secure install touch ~/.ssh/.uploaded_to_github"
  fi
  _press_space "Press space and confirm the System Events Control access"
  if ! _login_items >/dev/null 2>&1; then
    echo "❌ Error" >&2
    exit 1
  fi
  echo "Success"
}

# System Events happily adds a second item with the same name, so the list is
# checked first and read back after to judge the result: the "make" command
# reports no error of its own.
_add_login_item() {
  if _login_items | grep -q "$1"; then
    echo "$1 autostart already enabled"
    return 0
  fi
  target='tell application "System Events"'
  props="{name:\"$1\", path:\"$2\", hidden:false}"
  osascript -e "$target to make login item at end with properties $props" \
    >/dev/null 2>&1
  if ! _login_items | grep -q "$1"; then
    echo "❌ Failed to add $1 to login items, aborting" >&2
    exit 1
  fi
  echo "$1 autostart enabled"
}

# There is no cli option for the save path, so the key is edited into the ini
# in place, keeping whatever was set through the tray menu. QSettings sorts
# the keys inside a section, so a new one is appended to "[General]".
_flameshot_ini_set() {
  ini="$HOME/.config/flameshot/flameshot.ini"
  awk -v key="$1" -v value="$2" '
    $0 ~ "^" key "=" { print key "=" value; done = 1; next }
    /^\[/ && general && !done { print key "=" value; done = 1 }
    /^\[General\]/ { general = 1 }
    { print }
    END { if (!done) print key "=" value }
  ' "$ini" > "$ini.new" && mv "$ini.new" "$ini"
}

_configure_flameshot() {
  # "--autostart" writes the ini flag the tray checkbox reads and adds the
  # login item, but only while the flag is off, so an item removed later is
  # restored below instead. It also misreads the reply from System Events and
  # reports a failure while exiting 0: the login item list is what we judge
  # by. Hiding the tray icon leaves the daemon running: capture is started by
  # the "flameshot gui" command.
  /Applications/Flameshot.app/Contents/MacOS/flameshot \
    config --autostart true --trayicon false >/dev/null 2>&1
  # Flameshot rejects a save path that does not exist and falls back to its
  # default, so the directory is created first
  mkdir -p "$HOME/Screenshots"
  _flameshot_ini_set savePath "$HOME/Screenshots"
  # "Copy file path after save" in the tray menu
  _flameshot_ini_set copyPathAfterSave true
  if ! /Applications/Flameshot.app/Contents/MacOS/flameshot config --check \
    2>&1 | grep -q "No errors detected"; then
    echo "❌ Flameshot rejected its configuration, aborting" >&2
    exit 1
  fi
  _add_login_item Flameshot /Applications/Flameshot.app
}

_vlc_quit() {
  if ! pgrep -x VLC >/dev/null; then
    return 0
  fi
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application "VLC" to quit' \
    -e 'end ignoring'
  i=0
  while pgrep -x VLC >/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ VLC did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# VLC writes out every option, the defaults commented out, so the line is
# replaced in place. It ignores the "[module]" sections on load, so a key
# appended to a missing or partial file is read as well.
_vlcrc_set() {
  rc="$HOME/Library/Preferences/org.videolan.vlc/vlcrc"
  touch "$rc"
  awk -v key="$1" -v value="$2" '
    $0 ~ "^#?" key "=" { print key "=" value; done = 1; next }
    { print }
    END { if (!done) print key "=" value }
  ' "$rc" > "$rc.new" && mv "$rc.new" "$rc"
}

_configure_vlc() {
  # A running VLC writes its settings back on exit, overwriting ours
  _vlc_quit
  mkdir -p "$HOME/Library/Preferences/org.videolan.vlc"
  # A native fullscreen gets its own space, which Hammerspoon indicators
  # detect to hide themselves
  _vlcrc_set macosx-nativefullscreenmode 1
  # "Continue playback: Always"
  _vlcrc_set macosx-continue-playback 1
  echo "VLC configured"
}

# Hardcoded release from github.com/exeldro/obs-shaderfilter/releases. The
# .pkg holds just the plugin bundle and targets the system-wide plugin dir,
# so the bundle is unpacked into the per-user one instead: no sudo needed.
# 2.6.1 loads image textures only on OBS 33+: on older OBS it looks up
# libobs functions that are inline there and silently leaves them blank.
_install_obs_shaderfilter() {
  plugins="$HOME/Library/Application Support/obs-studio/plugins"
  if [ -e "$plugins/obs-shaderfilter.plugin" ]; then
    echo "obs-shaderfilter already installed"
    return 0
  fi
  ver="2.6.1"
  pkg="obs-shaderfilter-$ver-macos-universal.pkg"
  url="https://github.com/exeldro/obs-shaderfilter/releases/download"
  url="$url/$ver/$pkg"
  echo "Downloading obs-shaderfilter $ver..."
  if ! curl -fLSs -o "./$pkg" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    exit 1
  fi
  # "--expand-full" wants a directory that does not exist yet
  tmp=$(mktemp -d)
  pkgutil --expand-full "./$pkg" "$tmp/pkg"
  rm "./$pkg"
  bundle="$tmp/pkg/obs-shaderfilter.pkg/Payload/Library/Application Support"
  bundle="$bundle/obs-studio/plugins/obs-shaderfilter.plugin"
  mkdir -p "$plugins"
  cp -R "$bundle" "$plugins/"
  ret=$?
  rm -rf "$tmp"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to unpack obs-shaderfilter.plugin, aborting" >&2
    exit 1
  fi
}

_obs_quit() {
  if ! pgrep -x OBS >/dev/null; then
    return 0
  fi
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application "OBS" to quit' \
    -e 'end ignoring'
  i=0
  while pgrep -x OBS >/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ OBS did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# Sets a key inside an ini section, adding the section if it is missing
_obs_ini_set() {
  ini="$HOME/Library/Application Support/obs-studio/user.ini"
  touch "$ini"
  # Blank lines are held back so a new key lands before the section gap
  awk -v sec="[$1]" -v key="$2" -v value="$3" '
    /^$/ { blanks++; next }
    /^\[/ {
      if (insec && !done) { print key "=" value; done = 1 }
      insec = ($0 == sec)
    }
    { for (; blanks > 0; blanks--) print "" }
    insec && index($0, key "=") == 1 { print key "=" value; done = 1; next }
    { print }
    END {
      if (!done) {
        if (!insec) print sec
        print key "=" value
      }
      for (; blanks > 0; blanks--) print ""
    }
  ' "$ini" > "$ini.new" && mv "$ini.new" "$ini"
}

# An existing scene collection is updated only by "obs load", see
# "specs/obs-template.spec.md"
_configure_obs() {
  # A running OBS writes its collection and settings back on exit
  _obs_quit
  dir="$HOME/Library/Application Support/obs-studio/basic"
  mkdir -p "$dir"
  # Scene collections used to be stored in the repo
  if [ -L "$dir/scenes" ]; then
    rm "$dir/scenes"
    if [ -d ~/dotfiles/obs/scenes ] \
      && ! mv ~/dotfiles/obs/scenes "$dir/scenes"; then
      echo "❌ Failed to move '~/dotfiles/obs/scenes', aborting" >&2
      exit 1
    fi
    git -C ~/dotfiles config --remove-section filter.obs-scaling \
      2>/dev/null || true
  fi
  if ! [ -e "$dir/scenes/main.json" ] \
    && ! python3 ~/dotfiles/obs/template.py load; then
    echo "❌ Failed to load the OBS template, aborting" >&2
    exit 1
  fi
  _obs_ini_set Basic SceneCollection main
  _obs_ini_set Basic SceneCollectionFile main
  # Effect hotkeys are plain keys, which must not fire in other apps
  _obs_ini_set General HotkeyFocusType DisableHotkeysOutOfFocus
  # Since OBS 33 a key is seen as held only through an event tap, which needs
  # Input Monitoring even while OBS is focused: without it a held key is
  # released right after the press.
  open "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"
  _press_space "Add OBS to Input Monitoring (+ if not listed) and press space"
  echo "OBS configured"
}

_telemost_quit() {
  if ! pgrep -x Yandex.Telemost >/dev/null; then
    return 0
  fi
  # Without "ignoring" the quit fails with "User canceled" while still quitting
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application "Yandex Telemost" to quit' \
    -e 'end ignoring'
  i=0
  while pgrep -x Yandex.Telemost >/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Yandex Telemost did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# The menu bar icon setting is per account: Qt stores "<uid>/ShowTrayIcon" as
# "<uid>.ShowTrayIcon", and the uid appears only after the first sign-in. A
# top-level "ShowTrayIcon" is ignored. Telemost reads it only on start.
_configure_telemost() {
  domain=ru.yandex.Telemost
  # Without this flag the first launch registers Telemost as a login item.
  # There is no preference key for autostart: the app reads the state of its
  # own login item back, and only the app itself can unregister it.
  defaults write $domain AutostartInitialized -bool true
  uid=$(defaults read $domain UID 2>/dev/null)
  if [ -z "$uid" ]; then
    open -a "Yandex Telemost"
    _press_space "Sign in to Yandex Telemost and press space"
    i=0
    while [ -z "$uid" ]; do
      if [ $i -ge 100 ]; then
        echo "⚠️ Skipping Yandex Telemost settings: no signed in account"
        return 0
      fi
      sleep 0.2
      i=$((i+1))
      uid=$(defaults read $domain UID 2>/dev/null)
    done
  fi
  _telemost_quit
  defaults write $domain "$uid.ShowTrayIcon" -bool false
  open -a "Yandex Telemost"
  echo "Yandex Telemost configured"
}

_keepassxc_quit() {
  if ! pgrep -x KeePassXC >/dev/null; then
    return 0
  fi
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application "KeePassXC" to quit' \
    -e 'end ignoring'
  i=0
  while pgrep -x KeePassXC >/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ KeePassXC did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# Copied, not symlinked: KeePassXC keeps its KeeShare private key in this
# file, which must not end up in the repository. A running KeePassXC writes
# its settings back on exit, overwriting the copy.
_configure_keepassxc() {
  _keepassxc_quit
  dir="$HOME/Library/Application Support/KeePassXC"
  mkdir -p "$dir"
  if ! cp ~/dotfiles/keepassxc.ini "$dir/keepassxc.ini"; then
    echo "❌ Failed to copy keepassxc.ini, aborting" >&2
    exit 1
  fi
  echo "KeePassXC configured"
}

# Used by iTerm2 Python runtime
_install_rosetta() {
  if [ "$(uname -m)" != "arm64" ]; then
    return 0
  fi
  # Installer itself is a no-op if already installed, but still needs network
  # and a few seconds
  if [ -e /Library/Apple/usr/share/rosetta/rosetta ]; then
    echo "Rosetta already installed"
    return 0
  fi
  if ! softwareupdate --install-rosetta --agree-to-license; then
    echo "❌ Failed to install Rosetta, aborting" >&2
    exit 1
  fi
}

_install_xcode_tools() {
  # Path is reported even when the directory is gone, so check both
  path=$(xcode-select --print-path 2>/dev/null)
  if [ -n "$path" ] && [ -e "$path" ]; then
    echo "XCode command-line tools already installed"
    return 0
  fi
  xcode-select --install
  _press_space "Wait for the xcode-select GUI installer and press space"
}

# Via HTTPS: the SSH key may be not uploaded to GitHub yet
_clone_dotfiles() {
  if [ -e ~/dotfiles ]; then
    echo "Dotfiles already cloned"
  elif ! git clone https://github.com/grigoryvp/dotfiles.git ~/dotfiles; then
    echo "❌ Failed to clone dotfiles, aborting" >&2
    exit 1
  fi
}

_dock_tile() {
  # Emits one "persistent-apps" tile, which is what a "keep in dock" icon is.
  # Only the app url is given: the Dock fills in the rest of the fields
  # ("GUID", "book", "file-label") on restart.
  cat <<EOF
    <dict>
      <key>tile-type</key><string>file-tile</string>
      <key>tile-data</key>
      <dict>
        <key>file-data</key>
        <dict>
          <key>_CFURLString</key><string>file://$1/</string>
          <key>_CFURLStringType</key><integer>15</integer>
        </dict>
      </dict>
    </dict>
EOF
}

# The "keep in dock" icons, in the order they are shown. Finder is not a part
# of "persistent-apps" and is always shown first, so these land after it.
# Docker.app itself is a background-only launcher that ignores clicks once
# running; the dashboard app nested in it opens its window and also starts
# the backend.
_dock_apps() {
  cat <<'EOF'
/Applications/Anki.app
/Applications/Sketch.app
/Applications/Steam.app
/Applications/Discord.app
/System/Applications/Mail.app
/Applications/HEY.app
/Applications/Yandex Telemost.app
/Applications/WhatsApp.app
/Applications/Slack.app
/Applications/OBS.app
/Applications/zoom.us.app
/Applications/ChatGPT.app
/Applications/Claude.app
/Applications/Notion.app
/Applications/Linear.app
/Applications/Docker.app/Contents/MacOS/Docker Desktop.app
/Applications/Tailscale.app
/System/Applications/System Settings.app
/Applications/iTerm.app
/Applications/Visual Studio Code.app
/Applications/Google Chrome.app
/Applications/Double Commander.app
/Applications/KeePassXC.app
/Applications/Telegram.app
/Applications/Mimestream.app
/Applications/Notion Calendar.app
EOF
}

# The Dock drops a tile pointing at a missing app without a word, which looks
# exactly like the write being lost: such apps are left out up front.
_dock_installed_apps() {
  _dock_apps | while IFS= read -r app; do
    if [ -e "$app" ]; then echo "$app"; fi
  done
}

# Paths of the tiles the Dock currently keeps. The urls it writes back are
# percent-encoded, and a space is the only such character in our paths.
_dock_tile_paths() {
  defaults read com.apple.dock persistent-apps 2>/dev/null \
    | sed -n 's|.*"_CFURLString" = "file://||p' \
    | sed -e 's|/*";$||' -e 's|%20| |g'
}

_dock_write_tiles() {
  set --
  while IFS= read -r app; do
    set -- "$@" "$(_dock_tile "$app")"
  done <<EOF
$(_dock_installed_apps)
EOF
  defaults write com.apple.dock persistent-apps -array "$@"
}

_dock_pid() {
  pgrep -x -U "$(id -u)" Dock
}

_dock_mod_count() {
  defaults read com.apple.dock mod-count 2>/dev/null
}

# A running Dock writes the tiles it holds in memory back over ours, silently
# leaving the default Dock. Stopped, it can do nothing until SIGKILL, which
# leaves no exit handler to run either; launchd then starts a fresh one.
_dock_write_and_restart() {
  pid=$(_dock_pid)
  [ -n "$pid" ] && kill -STOP $pid
  _dock_write_tiles
  [ -n "$pid" ] && kill -KILL $pid
}

# A new Dock writes its state back a few seconds after start, bumping
# "mod-count": the tiles are judged after that write, not before.
_dock_settled() {
  old_pid=$1 old_mod=$2
  i=0
  while [ $i -lt 100 ]; do
    pid=$(_dock_pid)
    if [ -n "$pid" ] && [ "$pid" != "$old_pid" ] \
      && [ "$(_dock_mod_count)" != "$old_mod" ]; then
      return 0
    fi
    sleep 0.2
    i=$((i+1))
  done
  return 1
}

_dock_app_selected() {
  case "$1" in
    */Tailscale.app) [ -n "$use_tailscale" ] ;;
    */"Yandex Telemost.app") [ -n "$use_telemost" ] ;;
    */Steam.app) [ -n "$use_steam" ] ;;
    */Sketch.app) [ -n "$use_sketch" ] ;;
    */Anki.app) [ -n "$use_anki" ] ;;
  esac
}

_configure_dock_tiles() {
  missing=$(_dock_apps | while IFS= read -r app; do
    if ! [ -e "$app" ] && _dock_app_selected "$app"; then echo "  $app"; fi
  done)
  if [ -n "$missing" ]; then
    echo "⚠️ Not adding Dock tiles for apps that are not installed:" >&2
    echo "$missing" >&2
  fi
  want=$(_dock_installed_apps)
  i=0
  while [ $i -lt 5 ]; do
    old_pid=$(_dock_pid)
    _dock_write_and_restart
    old_mod=$(_dock_mod_count)
    _dock_settled "$old_pid" "$old_mod"
    if [ "$(_dock_tile_paths)" = "$want" ]; then
      echo "Dock tiles configured"
      return 0
    fi
    i=$((i+1))
  done
  echo "❌ Dock did not keep the tiles, aborting. It has instead:" >&2
  _dock_tile_paths | sed 's/^/  /' >&2
  exit 1
}

_symbolic_hotkey() {
  id=$1 enabled=$2 char=$3 keycode=$4 modifiers=$5
  # A macOS system shortcut is a numeric id in the AppleSymbolicHotKeys
  # dictionary. The key combination is always stored, even for a disabled
  # shortcut: without it the GUI shows the shortcut as unassigned instead of
  # disabled, and re-enabling it in the GUI is then impossible.
  # "char" is the unicode code point the key produces without shift (-1 for
  # keys that produce none), "keycode" is the hardware key and "modifiers" is
  # a bit mask: shift 0x20000, control 0x40000, option 0x80000, cmd 0x100000.
  # 65535 in "char"/"keycode" means "no key".
  target="com.apple.symbolichotkeys"
  defaults write $target AppleSymbolicHotKeys -dict-add "$id" "
    <dict>
      <key>enabled</key><$enabled/>
      <key>value</key>
      <dict>
        <key>type</key><string>standard</string>
        <key>parameters</key>
        <array>
          <integer>$char</integer>
          <integer>$keycode</integer>
          <integer>$modifiers</integer>
        </array>
      </dict>
    </dict>"
}

_input_source_layout() {
  # Emits one "AppleEnabledInputSources" entry for a plain keyboard layout.
  # The numeric id is Apple's id of the layout resource and must match the
  # name, otherwise the system drops the entry.
  cat <<EOF
    <dict>
      <key>InputSourceKind</key><string>Keyboard Layout</string>
      <key>KeyboardLayout ID</key><integer>$2</integer>
      <key>KeyboardLayout Name</key><string>$1</string>
    </dict>
EOF
}

# Id of the current input source, as Karabiner's "select_input_source"
# matches it: hs -c "hs.keycodes.currentSourceID()"
_configure_input_sources() {
  # Writing the whole array keeps this idempotent, unlike "-array-add".
  # Order here is the order of the input menu. Kotoeri needs two entries:
  # the input method itself and the mode it starts in; "RomajiTyping" plus
  # the "Japanese" mode is what the GUI calls "Japanese - Romaji".
  defaults write com.apple.HIToolbox AppleEnabledInputSources -array \
    "$(_input_source_layout ABC 252)" \
    "$(_input_source_layout RussianWin 19458)" \
    '<dict>
       <key>Bundle ID</key>
       <string>com.apple.inputmethod.Kotoeri.RomajiTyping</string>
       <key>Input Mode</key>
       <string>com.apple.inputmethod.Japanese</string>
       <key>InputSourceKind</key><string>Input Mode</string>
     </dict>' \
    '<dict>
       <key>Bundle ID</key>
       <string>com.apple.inputmethod.Kotoeri.RomajiTyping</string>
       <key>InputSourceKind</key><string>Keyboard Input Method</string>
     </dict>' \
    '<dict>
       <key>Bundle ID</key>
       <string>com.apple.CharacterPaletteIM</string>
       <key>InputSourceKind</key><string>Non Keyboard Input Method</string>
     </dict>'
  # The system re-adds the palette when it's missing from the list, takes
  # that for a newly added input source and turns the menu below back on.
  # The layout is switched by a Karabiner hotkey, so the menu bar indicator
  # only takes up space.
  defaults write com.apple.TextInputMenu visible -bool false
  # The menu bar caches the list
  killall TextInputMenuAgent 2>/dev/null || true
  # Writing the list with "defaults" posts no input source change
  # notification, so Karabiner keeps the list it read at startup and
  # "select_input_source" silently matches nothing. Restarting it makes
  # the new layouts selectable.
  karabiner_agent=org.pqrs.service.agent.karabiner_console_user_server
  launchctl kickstart -k "gui/$(id -u)/$karabiner_agent" 2>/dev/null || true
}

# Safari is sandboxed: "defaults" redirects this domain into the app
# container, which TCC denies unless the calling terminal is granted
# Full Disk Access. Under sudo the writes land in root's domain instead,
# which Safari never reads.
_configure_safari() {
  # Don't send search queries to Apple
  defaults write com.apple.Safari UniversalSearchEnabled false
  defaults write com.apple.Safari SuppressSearchSuggestions true
  # Show full URL in Safari address bar
  defaults write com.apple.Safari ShowFullURLInSmartSearchField true
  # Safari home page
  defaults write com.apple.Safari HomePage -string "about:blank"
  # Do not open files after downloading in Safari
  defaults write com.apple.Safari AutoOpenSafeDownloads false
  # Enable Safari develop menu
  defaults write com.apple.Safari IncludeDevelopMenu true
  # Safari search on page with "contains"
  defaults write com.apple.Safari FindOnPageMatchesWordStartsOnly false
  # Disable Safari auto correct
  defaults write com.apple.Safari WebAutomaticSpellingCorrectionEnabled false
  # Disable Safari auto fill
  defaults write com.apple.Safari AutoFillFromAddressBook false
  defaults write com.apple.Safari AutoFillPasswords false
  defaults write com.apple.Safari AutoFillCreditCardData false
  defaults write com.apple.Safari AutoFillMiscellaneousForms false
  # Safari must be closed: it rewrites its settings from memory on exit.
  # cfprefsd caches the domain and respawns on its own.
  killall cfprefsd 2>/dev/null || true
}

# Same TCC restriction as Safari. Unlike the "defaults" error, which only
# names the path, the skip message says what to grant.
_can_write_container_prefs() {
  if ls "$HOME/Library/Containers/$1/Data/Library/Preferences" \
    >/dev/null 2>&1; then
    return 0
  fi
  echo "⚠️ Skipping $1 settings: grant the terminal Full Disk Access"
  return 1
}

_configure_mail() {
  _can_write_container_prefs com.apple.mail || return 0
  # Copy email without name
  defaults write com.apple.mail AddressesIncludeNameOnPasteboard false
  # Disable inline attachments
  defaults write com.apple.mail DisableInlineAttachmentViewing true
}

_configure_preview() {
  _can_write_container_prefs com.apple.Preview || return 0
  # "Continuos scroll" by default for PDF preview
  defaults write com.apple.Preview kPVPDFDefaultPageViewModeOption 0
}

# Spotlight eats battery and SSD life. mdutil logs a line per volume even when
# nothing changes, so its output is kept back unless it actually fails.
_disable_spotlight() {
  if ! out=$(sudo mdutil -a -i off 2>&1); then
    echo "$out" >&2
    echo "❌ Failed to disable Spotlight indexing, aborting" >&2
    exit 1
  fi
  echo "Spotlight indexing disabled"
}

# The Shortcuts daemon. Rebuilds an ML index when LaunchServices registers or
# unregisters any app (install, update, removal, re-registration of the same
# version): minutes of a busy CPU core and a leaked 58MB model copy. "disable"
# only prevents the next load, so it takes full effect after a reboot.
_disable_siriactionsd() {
  label="com.apple.siriactionsd"
  if ! launchctl disable "gui/$(id -u)/$label"; then
    echo "❌ Failed to disable $label, aborting" >&2
    exit 1
  fi
  killall siriactionsd 2>/dev/null || true
  tmp=$(getconf DARWIN_USER_TEMP_DIR)
  rm -rf "${tmp:?}/$label/SbertQuantizedEmbeddingModel_"*.mlmodelc
  echo "siriactionsd disabled"
}

# "sudo_local" survives system updates, unlike "sudo" that includes it. An
# existing file is edited in place to keep any other modules added there.
_enable_sudo_touch_id() {
  pam="/etc/pam.d/sudo_local"
  if grep -q '^auth.*pam_tid\.so' "$pam" 2>/dev/null; then
    echo "Touch ID for sudo already enabled"
    return 0
  fi
  src="$pam"
  if ! [ -e "$src" ]; then
    src="$pam.template"
  fi
  tmp=$(mktemp)
  sed 's/^#\(auth.*pam_tid\.so\)/\1/' "$src" > "$tmp"
  if ! grep -q '^auth.*pam_tid\.so' "$tmp"; then
    echo "auth       sufficient     pam_tid.so" >> "$tmp"
  fi
  sudo install -m 644 -o root -g wheel "$tmp" "$pam"
  ret=$?
  rm "$tmp"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to write $pam, aborting" >&2
    exit 1
  fi
  echo "Touch ID for sudo enabled"
}

# Time zone from "sudo systemsetup -listtimezones"
_set_timezone() {
  tz="Europe/Amsterdam"
  zone="/var/db/timezone/zoneinfo/$tz"
  if [ "$(readlink /etc/localtime)" = "$zone" ]; then
    echo "TimeZone already set to $tz"
    return 0
  fi
  # systemsetup sets the zone and then logs an Admin framework error about it
  # anyway, on stdout, and always exits 0: hide everything it says and judge
  # by the symlink instead
  out=$(sudo systemsetup -settimezone "$tz" 2>&1)
  if [ "$(readlink /etc/localtime)" != "$zone" ]; then
    echo "$out" >&2
    echo "❌ Failed to set TimeZone to $tz, aborting" >&2
    exit 1
  fi
  echo "TimeZone set to $tz"
}

# "Restart automatically if the computer freezes". Same deal as the time zone:
# the setter exits 0 whatever happens and prints to stdout, so its output is
# kept back and the result read back with the getter.
_enable_restart_on_freeze() {
  if sudo systemsetup -getrestartfreeze 2>&1 | grep -q "Freeze: On"; then
    echo "Restart on freeze already enabled"
    return 0
  fi
  out=$(sudo systemsetup -setrestartfreeze on 2>&1)
  if ! sudo systemsetup -getrestartfreeze 2>&1 | grep -q "Freeze: On"; then
    echo "$out" >&2
    echo "❌ Failed to enable restart on freeze, aborting" >&2
    exit 1
  fi
  echo "Restart on freeze enabled"
}

# Screen Sharing for the current user only, reachable only via Tailscale.
# High Performance mode needs no switch here: the host allows it unless MDM
# sets "preventHighPerformanceConnections", the viewer picks it.
_configure_screen_sharing() {
  label="local.screensharing-guard"
  guard="/usr/local/libexec/screensharing-guard.sh"
  plist="/Library/LaunchDaemons/$label.plist"
  # Root runs it, so a copy outside the user-writable dotfiles
  if ! sudo install -d -o root -g wheel -m 755 /usr/local/libexec \
    || ! sudo install -o root -g wheel -m 755 \
      ~/dotfiles/screensharing-guard.sh "$guard"; then
    echo "❌ Failed to install '$guard', aborting" >&2
    exit 1
  fi
  sudo tee "$plist" >/dev/null <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>$guard</string></array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>60</integer>
  <key>LaunchEvents</key><dict>
    <key>com.apple.notifyd.matching</key><dict>
      <key>network_change</key><dict>
        <key>Notification</key>
        <string>com.apple.system.config.network_change</string>
      </dict>
    </dict>
  </dict>
</dict></plist>
EOF
  # Bootout returns before the job is gone, and bootstrap fails until it is
  sudo launchctl bootout "system/$label" 2>/dev/null || true
  i=0
  until sudo launchctl bootstrap system "$plist" 2>/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Failed to load '$plist', aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  # Synchronously, so the port is guarded before Screen Sharing opens it
  if ! sudo "$guard"; then
    echo "❌ Failed to load pf rules for Screen Sharing, aborting" >&2
    exit 1
  fi

  # Only the toggle in System Settings grants the daemon its TCC access:
  # loaded via launchctl, it authenticates the viewer and then reports
  # "Screen Sharing is not permitted"
  if ! sudo launchctl print system/com.apple.screensharing >/dev/null 2>&1
  then
    open "x-apple.systempreferences:com.apple.Sharing-Settings.extension"
    _press_space "Turn on Screen Sharing, then press space"
    if ! sudo launchctl print system/com.apple.screensharing >/dev/null 2>&1
    then
      echo "❌ Screen Sharing is not enabled, aborting" >&2
      exit 1
    fi
  fi

  # After the toggle, which may set up the group itself. By default the
  # group holds the "admin" group.
  group="com.apple.access_screensharing"
  user=$(id -un)
  if ! dscl . -read "/Groups/$group" >/dev/null 2>&1; then
    sudo dseditgroup -o create -q "$group"
  fi
  admin_uuid=$(dsmemberutil getuuid -G admin)
  if dscl . -read "/Groups/$group" NestedGroups 2>/dev/null \
    | grep -q "$admin_uuid"
  then
    sudo dseditgroup -o edit -d admin -t group "$group"
  fi
  if ! dscl . -read "/Groups/$group" GroupMembership 2>/dev/null \
    | grep -qw "$user"
  then
    sudo dseditgroup -o edit -a "$user" -t user "$group"
  fi
  echo "Screen Sharing enabled for $user via Tailscale only"
}

# Modern macOS ignores the "Automatic Keyboard Enabled" key in
# "com.apple.iokit.AmbientLightSensor": the backlight is owned by
# corebrightnessd and only its private client changes it. Auto brightness is
# turned off first, otherwise it lights the keyboard back up in the dark.
_disable_keyboard_backlight() {
  out=$(osascript -l JavaScript -e '
    ObjC.import("Foundation");
    $.NSBundle.bundleWithPath(
      "/System/Library/PrivateFrameworks/CoreBrightness.framework").load;
    const c = $.NSClassFromString("KeyboardBrightnessClient").alloc.init;
    const ids = ObjC.deepUnwrap(c.copyKeyboardBacklightIDs) || [];
    for (const id of ids) {
      c.enableAutoBrightnessForKeyboard(false, id);
      c.setBrightnessForKeyboard(0, id);
    }
    ids.map(id => c.isAutoBrightnessEnabledForKeyboard(id) ? 1
      : c.brightnessForKeyboard(id)).join(" ")' 2>&1)
  if [ -z "$out" ]; then
    echo "No keyboard backlight found"
    return 0
  fi
  for level in $out; do
    if [ "$level" != "0" ]; then
      echo "$out" >&2
      echo "❌ Failed to disable keyboard backlight, aborting" >&2
      exit 1
    fi
  done
  echo "Keyboard backlight disabled"
}

# Solid 64x64 #152535 PNG: the wallpaper store can only point at an image file,
# there is no "solid color" provider to name instead. The color is the title
# bar of the memory theme: the menu bar is transparent, so it blends with
# VSCode and iTerm2 headers. The sRGB chunk is required, an untagged image
# is shifted by color matching and the match is lost.
_write_wallpaper_png() {
  mkdir -p "$HOME/.local/share"
  base64 -d > "$HOME/.local/share/wallpaper-memory.png" <<'EOF'
iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAAXNSR0IArs4c6QAA
AFBJREFUeNrtz0EJAAAIBLArYQQj2L+aEXwLgxVYque1CAgICAgICAgICAgICAgI
CAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAhcFv8r8Fuin51DAAAAAElF
TkSuQmCC
EOF
}

# Desktop and lock screen pictures live in the wallpaper store, not in a
# preferences domain.
_set_background() {
  img="$HOME/.local/share/wallpaper-memory.png"
  _write_wallpaper_png
  dir=$(mktemp -d)
  cat > "$dir/choice.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>type</key><string>imageFile</string>
  <key>url</key><dict><key>relative</key><string>file://$img</string></dict>
</dict></plist>
EOF
  # The store embeds the choice as a binary plist inside its own plist
  plutil -convert binary1 -o "$dir/choice.bplist" "$dir/choice.xml"
  cfg=$(base64 < "$dir/choice.bplist")
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  # "$null" is how the store spells an unset option
  content="<dict>
        <key>Choices</key>
        <array><dict>
          <key>Configuration</key><data>$cfg</data>
          <key>Files</key><array/>
          <key>Provider</key><string>com.apple.wallpaper.choice.image</string>
        </dict></array>
        <key>EncodedOptionValues</key><string>\$null</string>
        <key>Shuffle</key><string>\$null</string>
      </dict>"
  cat > "$dir/Index.xml" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>AllSpacesAndDisplays</key>
  <dict>
    <key>Linked</key>
    <dict>
      <key>Content</key>$content
      <key>LastSet</key><date>$now</date>
      <key>LastUse</key><date>$now</date>
    </dict>
    <key>Type</key><string>linked</string>
  </dict>
  <key>Displays</key><dict/>
  <key>Spaces</key><dict/>
  <key>SystemDefault</key>
  <dict>
    <key>Linked</key>
    <dict>
      <key>Content</key>$content
      <key>LastSet</key><date>$now</date>
      <key>LastUse</key><date>$now</date>
    </dict>
    <key>Type</key><string>linked</string>
  </dict>
</dict></plist>
EOF
  store="$HOME/Library/Application Support/com.apple.wallpaper/Store"
  mkdir -p "$store"
  if ! plutil -convert binary1 -o "$store/Index.plist" "$dir/Index.xml"; then
    echo "❌ Failed to write the wallpaper store, aborting" >&2
    rm -rf "$dir"
    exit 1
  fi
  rm -rf "$dir"
  # The agent keeps the store in memory and only reads it on start
  killall WallpaperAgent 2>/dev/null || true
  echo "Desktop and lock screen background set"
}

# Published at docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
# and api.github.com/meta
_github_host_keys() {
  cat <<'EOF'
github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl
github.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=
github.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=
EOF
}

# ssh-keyscan trusts whatever the network answers: the scanned keys are taken
# as is only if they are the published ones. A mismatch is either a key
# rotation not yet reflected here, or a MITM.
_add_github_host_keys() {
  hosts="$HOME/.ssh/known_hosts"
  if ssh-keygen -F github.com -f "$hosts" >/dev/null 2>&1; then
    echo "GitHub host keys already known"
    return 0
  fi
  # Comment lines with the server banner go to stdout as well
  scanned=$(ssh-keyscan -t ed25519,ecdsa,rsa github.com 2>/dev/null \
    | grep -v '^#')
  if [ -z "$scanned" ]; then
    echo "❌ Failed to scan GitHub host keys, aborting" >&2
    exit 1
  fi
  unknown=$(echo "$scanned" | grep -vxF "$(_github_host_keys)")
  if [ -n "$unknown" ]; then
    echo "⚠️ GitHub host keys differ from the published ones:" >&2
    echo "$unknown" | ssh-keygen -lf - >&2
    echo "Compare with docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints" >&2
    printf "Type 'yes' to trust the scanned keys: "
    read -r answer
    if [ "$answer" != "yes" ]; then
      echo "❌ GitHub host keys not trusted, aborting" >&2
      exit 1
    fi
  fi
  echo "$scanned" >> "$hosts"
  echo "GitHub host keys added"
}

# The passphrase only protects copies of the key file: nobody types it, the
# login keychain keeps it, and /usr/bin/ssh reads it from there (UseKeychain).
# A throwaway agent is used to store it: the one in SSH_AUTH_SOCK may be a
# brew ssh-agent holding other keys.
_generate_ssh_key() {
  key="$HOME/.ssh/id_ed25519"
  if [ -e "$key" ]; then
    echo "SSH key already generated"
    return 0
  fi
  mkdir -p ~/.ssh
  chmod 700 ~/.ssh
  pass=$(openssl rand -base64 32)
  if ! ssh-keygen -q -t ed25519 -N "$pass" -f "$key"; then
    echo "❌ Failed to generate '$key', aborting" >&2
    exit 1
  fi
  tmp=$(mktemp -d)
  cat > "$tmp/askpass" <<'EOF'
#!/bin/sh
printf '%s\n' "$SSH_KEY_PASS"
EOF
  chmod 700 "$tmp/askpass"
  (
    # Otherwise a failed agent start leaves ssh-add the caller's agent
    unset SSH_AUTH_SOCK SSH_AGENT_PID
    eval "$(/usr/bin/ssh-agent -s -a "$tmp/agent")" >/dev/null
    [ -n "$SSH_AGENT_PID" ] || exit 1
    SSH_KEY_PASS=$pass SSH_ASKPASS="$tmp/askpass" SSH_ASKPASS_REQUIRE=force \
      /usr/bin/ssh-add -q --apple-use-keychain "$key" </dev/null
    ret=$?
    /usr/bin/ssh-agent -k >/dev/null
    exit $ret
  )
  ret=$?
  rm -rf "$tmp"
  pass=
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to save the SSH key passphrase to the keychain, aborting" >&2
    exit 1
  fi
  # The marker belongs to the previous key
  rm -f ~/.ssh/.uploaded_to_github
  echo "SSH key generated, its passphrase is in the login keychain"
}

# Brew openssh, which may come first in PATH, lacks Apple's UseKeychain. The
# key is read from the file, not from an agent: a brew ssh-agent in
# SSH_AUTH_SOCK can't take the passphrase from the keychain.
_configure_github_ssh() {
  cfg="$HOME/.ssh/config"
  if grep -q '^Host github\.com$' "$cfg" 2>/dev/null; then
    echo "SSH for GitHub already configured"
  else
    # Prepended: ssh takes the first value it finds for each option
    cat > "$cfg.new" <<'EOF'
IgnoreUnknown UseKeychain

Host github.com
    IdentityAgent none
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    UseKeychain yes

EOF
    cat "$cfg" >> "$cfg.new" 2>/dev/null
    chmod 600 "$cfg.new" && mv "$cfg.new" "$cfg"
  fi
  # Don't break existing git config, if any
  if ! [ -e ~/.gitconfig ]; then
    printf '[include]\npath = ~/dotfiles/git-cfg.toml\n' > ~/.gitconfig
  fi
  git config --global core.sshCommand /usr/bin/ssh
}

# Skill Manager sources (specs/sm.spec.md)
_clone_skills() {
  if ! [ -e ~/.ssh/.uploaded_to_github ]; then
    echo "Not cloning skills since ssh keys are not uploaded"
    return 0
  fi
  mkdir -p ~/skills
  for pair in public-skills:skills private-skills:private-skills; do
    dir="$HOME/skills/${pair%%:*}"
    if [ -e "$dir" ]; then
      echo "$dir already cloned"
    else
      if ! git clone "git@github.com:grigoryvp/${pair#*:}.git" "$dir"; then
        echo "❌ Failed to clone $dir, aborting" >&2
        exit 1
      fi
    fi
  done
}

# Each keepassxc-cli call asks the master password, so it is asked once
# per run and kept until configure() ends
_kdbx_unlock() {
  kdbx=~/dotfiles/auth/passwords.kdbx
  until [ -n "$kdbx_pass" ]; do
    printf 'Password of %s: ' "$kdbx"
    stty -echo
    read -r kdbx_pass
    stty echo
    echo
    if ! printf '%s\n' "$kdbx_pass" | keepassxc-cli ls -q "$kdbx" >/dev/null
    then
      kdbx_pass=
    fi
  done
}

# Usage: _kdbx_show entry [keepassxc-cli show options]
_kdbx_show() {
  entry=$1
  shift
  printf '%s\n' "$kdbx_pass" | keepassxc-cli show -q -s "$@" "$kdbx" "$entry"
}

# Copies stdin. Unlike pbcopy, marks it as concealed, so clipboard managers
# (nspasteboard.org) keep it out of their history.
_clip() {
  osascript -l JavaScript -e '
    ObjC.import("AppKit");
    const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
    const text = $.NSString.alloc.initWithDataEncoding(
      data, $.NSUTF8StringEncoding);
    const pb = $.NSPasteboard.generalPasteboard;
    pb.clearContents;
    pb.setStringForType(text, "public.utf8-plain-text");
    pb.setStringForType("", "org.nspasteboard.ConcealedType");' >/dev/null
}

# Succeeds on 'c', fails on space, ignores other keys
_ask_copy_again() {
  printf "%s: 'c' to copy again, 'space' to continue\n" "$1"
  _wait_key "c "
  [ "$key" = c ]
}

# Called once the copied secret is used, so it does not stay in the clipboard
_clip_clear() {
  printf '' | _clip
}

# Usage: _clip_until_continue prompt command [args]
# The command is rerun on each copy, so a TOTP code is generated anew.
_clip_until_continue() {
  prompt=$1
  shift
  while :; do
    value=$("$@")
    if [ -z "$value" ]; then
      echo "❌ Nothing to copy for '$prompt', aborting" >&2
      exit 1
    fi
    printf '%s' "$value" | _clip
    _ask_copy_again "$prompt" || break
  done
  value=
}

# Usage: _write_env_password name entry
# For passwords that are the same on all computers
_write_env_password() {
  if grep -q "^export $1=." ~/.env; then
    return 0
  fi
  _kdbx_unlock
  pass=$(_kdbx_show "$2" --attributes password)
  # Goes unquoted into ~/.env, the CouchDB config and replication URLs
  case "$pass" in
    ""|*[!A-Za-z0-9._-]*)
      echo "❌ The password in the $2 entry is empty or has characters" \
        "other than A-Z a-z 0-9 . _ -, aborting" >&2
      exit 1
      ;;
  esac
  printf 'export %s=%s\n' "$1" "$pass" >> ~/.env
  pass=
}

# Secrets of the 1mcp backends (1mcp/mcp.json), Hammerspoon, CouchDB and
# tools, kept out of the repository. Each is appended only when missing.
_write_env_secrets() {
  touch ~/.env
  chmod 600 ~/.env
  # A file edited by hand may have no line end
  [ -z "$(tail -c 1 ~/.env)" ] || echo >> ~/.env
  # Without a key the AnkiMCP add-on serves any local process
  if ! grep -q '^export ANKIMCP_API_KEY=' ~/.env; then
    printf 'export ANKIMCP_API_KEY=%s\n' "$(openssl rand -hex 32)" >> ~/.env
  fi
  # Left empty by hand on computers that should not lead the etcd cluster
  if [ -n "$use_etcd" ] && ! grep -q '^export IS_ETCD_LEADER=' ~/.env; then
    echo 'export IS_ETCD_LEADER=1' >> ~/.env
  fi
  if [ -z "$use_passwords" ]; then
    echo "Not writing secrets to ~/.env since passwords are not loaded"
    return 0
  fi
  if ! grep -q '^export TELEGRAM_APP_ID=' ~/.env; then
    _kdbx_unlock
    out=$(_kdbx_show Telegram --attributes api_id --attributes api_hash)
    id=$(echo "$out" | sed -n 1p)
    hash=$(echo "$out" | sed -n 2p)
    if [ -z "$id" ] || [ -z "$hash" ]; then
      echo "❌ No api_id/api_hash in the Telegram entry, aborting" >&2
      exit 1
    fi
    printf 'export TELEGRAM_APP_ID=%s\nexport TELEGRAM_APP_HASH=%s\n' \
      "$id" "$hash" >> ~/.env
  fi
  # For the URL shortener of Hammerspoon
  if ! grep -q '^export VK_SHORTENER_TOKEN=' ~/.env; then
    _kdbx_unlock
    token=$(_kdbx_show vk.gvp-url-shortener --attributes token)
    if [ -z "$token" ]; then
      echo "❌ No token in the vk.gvp-url-shortener entry, aborting" >&2
      exit 1
    fi
    printf 'export VK_SHORTENER_TOKEN=%s\n' "$token" >> ~/.env
  fi
  if [ -n "$use_couchdb" ]; then
    # Computers replicate with each other
    _write_env_password COUCHDB_PASSWORD couchdb
  fi
  if [ -n "$use_etcd" ]; then
    # Computers are members of one cluster
    _write_env_password ETCD_PASSWORD etcd
  fi
  _write_env_password SCREEN_MCP_TOKEN screen-mcp
}

# Only listens on localhost, Tailscale itself forwards the tailnet port: the
# tailnet address does not exist until Tailscale starts after login.
_configure_couchdb() {
  # Not the config from brew, which is replaced on upgrade. CouchDB writes
  # the password hash and the server uuid back into this one.
  ini="$HOME/.config/couchdb/local.ini"
  pass=$(sed -n 's/^export COUCHDB_PASSWORD=//p' ~/.env)
  if ! [ -e "$ini" ]; then
    mkdir -p "${ini%/*}"
    (umask 077 && cat > "$ini") <<EOF
[couchdb]
single_node = true

[chttpd]
bind_address = 127.0.0.1

[log]
level = warning

[admins]
admin = $pass
EOF
  fi
  # Not "brew services": its plist can't set the config and epmd address
  label="local.couchdb"
  plist="$HOME/Library/LaunchAgents/$label.plist"
  opt="/opt/homebrew/opt/couchdb"
  log="$HOME/Library/Logs/couchdb.log"
  mkdir -p "$HOME/Library/LaunchAgents"
  # Without the address epmd of Erlang listens on all interfaces
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>$opt/bin/couchdb</string></array>
  <key>EnvironmentVariables</key><dict>
    <key>COUCHDB_INI_FILES</key><string>$opt/etc/default.ini $ini</string>
    <key>ERL_EPMD_ADDRESS</key><string>127.0.0.1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict></plist>
EOF
  # Bootout returns before the agent is gone, and bootstrap fails until it is
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  i=0
  until launchctl bootstrap "gui/$(id -u)" "$plist" 2>/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Failed to load '$plist', aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  i=0
  # The password goes via stdin to stay out of the process list
  until printf 'user = "admin:%s"\n' "$pass" \
    | curl -sf -m 2 -K - http://127.0.0.1:5984/_all_dbs >/dev/null
  do
    if [ $i -ge 150 ]; then
      echo "❌ CouchDB did not start or rejects the password from ~/.env," \
        "see $log, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  pass=
  echo "CouchDB configured"
}

# Usage: _serve_tcp name port...
# Forwards tailnet ports to the same ports on localhost
_serve_tcp() {
  name=$1
  shift
  # The cask does not add the cli to PATH
  ts=/Applications/Tailscale.app/Contents/MacOS/Tailscale
  until TAILSCALE_BE_CLI=1 "$ts" status >/dev/null 2>&1; do
    open -a Tailscale
    _press_space "Log in to Tailscale, then press space"
  done
  # Kept by Tailscale across restarts
  for port in "$@"; do
    if ! TAILSCALE_BE_CLI=1 "$ts" serve --bg \
      --tcp "$port" "tcp://127.0.0.1:$port"
    then
      echo "❌ Failed to serve $name via Tailscale, aborting" >&2
      exit 1
    fi
  done
  echo "$name served via Tailscale"
}

_configure_couchdb_sync() {
  label="local.couchdb-sync"
  plist="$HOME/Library/LaunchAgents/$label.plist"
  log="$HOME/Library/Logs/couchdb-sync.log"
  # A network change is when peers come and go
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>$HOME/dotfiles/couchdb-sync.sh</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>60</integer>
  <key>LaunchEvents</key><dict>
    <key>com.apple.notifyd.matching</key><dict>
      <key>network_change</key><dict>
        <key>Notification</key>
        <string>com.apple.system.config.network_change</string>
      </dict>
    </dict>
  </dict>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict></plist>
EOF
  # Bootout returns before the agent is gone, and bootstrap fails until it is
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  i=0
  until launchctl bootstrap "gui/$(id -u)" "$plist" 2>/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Failed to load '$plist', aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  echo "CouchDB sync configured"
}

# Usage: _load_agent label
# (Re)starts ~/Library/LaunchAgents/<label>.plist
_load_agent() {
  plist="$HOME/Library/LaunchAgents/$1.plist"
  # Bootout returns before the agent is gone, and bootstrap fails until it is
  launchctl bootout "gui/$(id -u)/$1" 2>/dev/null || true
  i=0
  until launchctl bootstrap "gui/$(id -u)" "$plist" 2>/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Failed to load '$plist', aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# Two agents: etcd itself, which has no config and exits until the device is
# in a cluster, and etcd-sync.sh, which joins the cluster and writes the config
_configure_etcd() {
  agents="$HOME/Library/LaunchAgents"
  log="$HOME/Library/Logs"
  conf="$HOME/.config/etcd/etcd.yml"
  bin="/opt/homebrew/opt/etcd/bin/etcd"
  mkdir -p "$agents"
  cat > "$agents/local.etcd.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.etcd</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>-c</string>
    <string>[ -e "$conf" ] || exit 0; exec "$bin" --config-file "$conf"</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>StandardOutPath</key><string>$log/etcd.log</string>
  <key>StandardErrorPath</key><string>$log/etcd.log</string>
</dict></plist>
EOF
  cat > "$agents/local.etcd-sync.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.etcd-sync</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>$HOME/dotfiles/etcd-sync.sh</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>60</integer>
  <key>StandardOutPath</key><string>$log/etcd-sync.log</string>
  <key>StandardErrorPath</key><string>$log/etcd-sync.log</string>
</dict></plist>
EOF
  _load_agent local.etcd
  _load_agent local.etcd-sync
  echo "etcd configured, joins the cluster in background, see" \
    "$log/etcd-sync.log"
}

# One agent for the tasks of ~/dotfiles/tools and ~/tools, which are found at
# each run. See tools/specs/periodic.md
_configure_periodic() {
  log="$HOME/Library/Logs/periodic.log"
  # Unlike StartInterval, StartCalendarInterval is not missed during sleep
  cat > "$HOME/Library/LaunchAgents/local.periodic.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.periodic</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>$HOME/dotfiles/tools/periodic.sh</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StartCalendarInterval</key><dict>
    <key>Minute</key><integer>0</integer>
  </dict>
  <key>StandardOutPath</key><string>$log</string>
  <key>StandardErrorPath</key><string>$log</string>
</dict></plist>
EOF
  _load_agent local.periodic
  echo "Periodic tasks configured, see $log"
}

# 1mcp runs mcp-tg over stdio. The HTTP daemon of the brew formula would use
# the same session at the same time, and Telegram revokes a session key seen
# from two places.
_configure_mcp_tg() {
  brew services stop mcp-tg >/dev/null 2>&1 || true
  # Keychain item written by "mcp-tg login"
  if security find-generic-password -s mcp-tg >/dev/null 2>&1; then
    echo "mcp-tg already logged in"
    return 0
  fi
  if [ -z "$use_passwords" ]; then
    echo "Not logging in mcp-tg since passwords are not loaded"
    return 0
  fi
  echo "Log in to Telegram (+88804175396) for mcp-tg"
  _kdbx_unlock
  # Copied before the login: "mcp-tg login" holds the terminal until done
  _clip_until_continue "Telegram 2FA password copied" \
    _kdbx_show Telegram --attributes password
  login_ok=1
  (. ~/.env && mcp-tg login) || login_ok=
  # Cleared on failure as well, before the abort
  _clip_clear
  if [ -z "$login_ok" ]; then
    echo "❌ Failed to log in mcp-tg, aborting" >&2
    exit 1
  fi
}

# The MCP server starts with Sketch, which 1mcp/app_bridge.py launches on
# demand
_configure_sketch() {
  defaults write com.bohemiancoding.sketch3 mcpServerAutostart -bool true
  echo "Sketch configured"
}

_anki_running() {
  [ -n "$(lsappinfo find bundleid=net.ankiweb.anki)" ]
}

_anki_quit() {
  if ! _anki_running; then
    return 0
  fi
  osascript \
    -e 'ignoring application responses' \
    -e 'tell application id "net.ankiweb.anki" to quit' \
    -e 'end ignoring'
  i=0
  while _anki_running; do
    if [ $i -ge 100 ]; then
      echo "❌ Anki did not quit, aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

# AnkiMCP add-on (ankimcp.ai), hardcoded release from
# github.com/ankimcp/anki-mcp-server-addon/releases. The dir is named by its
# AnkiWeb code, so Anki updates it from AnkiWeb later.
_configure_anki() {
  # Anki writes add-on settings back to meta.json on exit
  _anki_quit
  addons="$HOME/Library/Application Support/Anki2/addons21"
  # AnkiConnect: one more HTTP server with no authentication
  rm -rf "$addons/2055492159"
  dir="$addons/124672614"
  if [ -e "$dir/__init__.py" ]; then
    echo "AnkiMCP already installed"
  else
    ver="0.42.0"
    url="https://github.com/ankimcp/anki-mcp-server-addon/releases/download"
    url="$url/v$ver/anki_mcp_server.ankiaddon"
    echo "Downloading AnkiMCP $ver..."
    tmp=$(mktemp -d)
    if ! curl -fLSs -o "$tmp/addon.zip" "$url"; then
      echo "❌ Failed to download '$url', aborting" >&2
      rm -rf "$tmp"
      exit 1
    fi
    mkdir -p "$dir"
    unzip -q -o "$tmp/addon.zip" -d "$dir"
    ret=$?
    rm -rf "$tmp"
    if [ $ret -ne 0 ]; then
      echo "❌ Failed to unpack AnkiMCP, aborting" >&2
      exit 1
    fi
  fi
  meta="$dir/meta.json"
  if ! [ -e "$meta" ]; then
    echo '{}' > "$meta"
  fi
  # Without "mod" Anki takes the add-on for outdated and offers an update
  # from AnkiWeb. The manifest carries the release time.
  mod=$(yq '.mod' "$dir/manifest.json")
  key=$(sed -n 's/^export ANKIMCP_API_KEY=//p' ~/.env)
  if ! MOD="$mod" KEY="$key" yq -i '
    .name = "AnkiMCP Server" |
    .mod = (.mod // env(MOD)) |
    .config.http_api_key = strenv(KEY)' "$meta"; then
    echo "❌ Failed to configure AnkiMCP, aborting" >&2
    exit 1
  fi
  echo "Anki configured"
}

# Hardcoded release from github.com/1mcp-app/agent/releases
_install_1mcp() {
  ver="0.40.4"
  if [ "$(~/.local/bin/1mcp --version 2>/dev/null)" = "$ver" ]; then
    echo "1mcp $ver already installed"
    return 0
  fi
  if [ "$(uname -m)" = "arm64" ]; then
    name="1mcp-darwin-arm64"
  else
    name="1mcp-darwin-x64"
  fi
  url="https://github.com/1mcp-app/agent/releases/download/v$ver/$name.tar.gz"
  echo "Downloading 1mcp $ver..."
  tmp=$(mktemp -d)
  if ! curl -fLSs -o "$tmp/1mcp.tar.gz" "$url"; then
    echo "❌ Failed to download '$url', aborting" >&2
    rm -rf "$tmp"
    exit 1
  fi
  mkdir -p ~/.local/bin
  tar -xzf "$tmp/1mcp.tar.gz" -C "$tmp" && mv "$tmp/$name" ~/.local/bin/1mcp
  ret=$?
  rm -rf "$tmp"
  if [ $ret -ne 0 ]; then
    echo "❌ Failed to unpack 1mcp, aborting" >&2
    exit 1
  fi
}

# The OAuth consent page of 1mcp asks for the admin password
_bootstrap_1mcp_admin() {
  if security find-generic-password -s 1mcp-admin -a admin >/dev/null 2>&1
  then
    echo "1mcp admin already created"
    return 0
  fi
  pass=$(openssl rand -hex 16)
  if ! ~/.local/bin/1mcp admin bootstrap --username admin --password "$pass"
  then
    echo "❌ Failed to create 1mcp admin, aborting" >&2
    exit 1
  fi
  security add-generic-password -s 1mcp-admin -a admin -w "$pass"
}

# MCP gateway for all agents (README.md "Login agents"). The PATH lets
# 1mcp/mcp.json name its commands without the home dir.
_configure_1mcp() {
  # Resolve audio dependencies before the gateway's first stdio handshake.
  for backend in mic speaker; do
    if ! "$HOME/dotfiles/agents/mcp/$backend.py" </dev/null; then
      echo "⚠️ Failed to prepare '$backend' MCP server, it may not work" >&2
    fi
  done
  mkdir -p ~/.config/1mcp
  ln -fs ~/dotfiles/1mcp/mcp.json ~/.config/1mcp/mcp.json
  # 1mcp substitutes variables of mcp.json from the .env next to it
  ln -fs ~/.env ~/.config/1mcp/.env
  ~/.local/bin/1mcp telemetry disable >/dev/null
  label="app.1mcp.agent"
  plist="$HOME/Library/LaunchAgents/$label.plist"
  path="$HOME/dotfiles/1mcp:$HOME/dotfiles/agents/mcp"
  path="$path:$HOME/.local/bin:$HOME/.local/share/mise/shims"
  path="$path:/opt/homebrew/bin:/usr/bin:/bin"
  mkdir -p "$HOME/Library/LaunchAgents"
  # Without async loading HTTP waits for all backends, and on the first run
  # app_bridge.py launches the apps to fill its cache, which takes ~1 min.
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$HOME/.local/bin/1mcp</string>
    <string>serve</string>
    <string>--transport</string><string>http</string>
    <string>--host</string><string>127.0.0.1</string>
    <string>--port</string><string>3050</string>
    <string>--external-url</string><string>http://127.0.0.1:3050</string>
    <string>--enable-auth</string>
    <string>--enable-async-loading</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>$path</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/1mcp.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/1mcp.log</string>
</dict></plist>
EOF
  # A loaded agent keeps the old plist and binary. Bootout returns before the
  # agent is gone, and bootstrap fails until it is.
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  i=0
  until launchctl bootstrap "gui/$(id -u)" "$plist" 2>/dev/null; do
    if [ $i -ge 100 ]; then
      echo "❌ Failed to load '$plist', aborting" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  i=0
  until curl -sf -m 1 http://127.0.0.1:3050/health/live >/dev/null; do
    if [ $i -ge 150 ]; then
      echo "❌ 1mcp did not start, see ~/Library/Logs/1mcp.log" >&2
      exit 1
    fi
    sleep 0.2
    i=$((i+1))
  done
  _bootstrap_1mcp_admin
  echo "1mcp configured"
}

test() {
  _configure_wox
}

configure() {
  _select_components
  # Goes before the rest so every later sudo takes a fingerprint
  _enable_sudo_touch_id
  # Before the hint below: a new key drops the upload marker
  _generate_ssh_key
  _request_automation_access
  # Allows git clone without fingerprint confirmation
  _add_github_host_keys
  _install_rosetta
  _install_xcode_tools
  # Need git from the command-line tools
  _clone_dotfiles
  _configure_github_ssh
  if [ -e /opt/homebrew/bin/brew ]; then
    echo "Homebrew already installed"
  else
    # This will require sudo access and waits for confirmation
    host="raw.githubusercontent.com"
    url="https://$host/Homebrew/install/HEAD/install.sh"
    /bin/bash -c "$(curl -fsSL "$url")"
  fi
  # Add homebrew to path for the rest of the script
  eval "$(/opt/homebrew/bin/brew shellenv)"

  # Group settings that require sudo together

  _disable_spotlight
  # Tends to hang with 100% cpu load
  target="/System/Library/LaunchAgents/com.apple.ReportCrash.plist"
  launchctl unload -w $target 2>/dev/null
  _disable_siriactionsd
  _set_timezone
  # Wake on lid open
  sudo pmset -a lidwake 1
  _enable_restart_on_freeze
  # No sleep if not explicitly instructed to do so
  sudo pmset -a displaysleep 0
  sudo pmset -a sleep 0
  # "Slightly dim the display on battery"
  sudo pmset -b lessbright 0
  if [ -n "$use_tailscale" ]; then
    _configure_screen_sharing
  fi

  # requires fda
  # _configure_safari

  brew update --verbose
  # For Python 3.10.0 on Apple Silicon
  _brew_install readline openssl
  # For PHP
  _brew_install autoconf
  # For Ruby 3.2
  _brew_install libyaml
  # For keepassxc-cli
  _brew_install --build-from-source libgpg-error
  # The "docker" and "tailscale" casks were renamed: those names now belong to
  # cli-only formulae
  _brew_install --cask docker-desktop
  if [ -n "$use_tailscale" ]; then
    _brew_install --cask tailscale-app
    # Remote Screen Sharing goes via Tailscale, which runs only after login
    _add_login_item Tailscale /Applications/Tailscale.app
  fi
  _brew_install_packages
  if [ -n "$use_telemost" ]; then
    _brew_install yandextelemost
  fi
  if [ -n "$use_couchdb" ]; then
    _brew_install couchdb
  fi
  if [ -n "$use_etcd" ]; then
    _brew_install etcd
  fi
  if [ -n "$use_steam" ]; then
    _brew_install steam
  fi
  if [ -n "$use_sketch" ]; then
    _brew_install sketch
  fi
  if [ -n "$use_anki" ]; then
    _brew_install anki
  fi
  _unquarantine_fonts

  # Need to check for network issues
  # brew install orbstack

  if [ -e ~/.local/bin/uvc-util ]; then
    echo "uvc-util already installed"
  else
    echo "Installing uvc-util..."
    CUR_DIR=$(pwd)
    git clone https://github.com/jtfrey/uvc-util.git
    # Pinned: built from source without review, upstream idle since 2024
    if ! git -C uvc-util checkout -q 8110da7025c95eea3096a7181af9a46c0cc7ac37
    then
      echo "❌ Failed to check out the pinned uvc-util commit, aborting" >&2
      exit 1
    fi
    cd uvc-util/src
    gcc -o uvc-util -framework IOKit -framework Foundation \
      uvc-util.m UVCController.m UVCType.m UVCValue.m
    chmod +x uvc-util
    mkdir -p ~/.local/bin/
    cp uvc-util ~/.local/bin/
    cd $CUR_DIR
    rm -rf uvc-util
  fi

  _install_hey

  _install_doublecmd

  _install_telegram

  _install_flameshot
  _configure_flameshot
  open -a Flameshot

  # Keeps the play/pause key from launching Apple Music
  _add_login_item noTunes /Applications/noTunes.app
  # Nothing to click in the menu bar icon: the app just blocks Music. Written
  # before the app starts, since it rewrites the domain from memory on exit.
  defaults write digital.twisted.noTunes hideIcon -bool true
  open -a noTunes

  # The app keeps running the server in the background, its UI is opened from
  # the Hammerspoon menu. AppKit reads the visibility of a status item by its
  # autosave name on the start of the app.
  defaults write com.electron.ollama "NSStatusItem VisibleCC Item-0" -bool false

  # For installing Swift
  mise settings experimental=true

  mise use -g python@3.14.5
  mise use -g node@24.16.0
  mise use -g ruby@4.0.5
  mise use -g lua@5.5.1
  mise use -g go@1.27.5
  # They sign the package incorrectly
  MISE_AQUA_GITHUB_ATTESTATIONS=false mise use -g golangci-lint@2.16.0
  # No prebuilt binaries, fails to compile from source
  _brew_install php
  mise use -g swift@6.3

  # For agents
  uv tool install ruff

  if [ -e ~/.ssh/.uploaded_to_github ]; then
    echo "SSH key already uploaded to GitHub"
  elif [ -z "$use_passwords" ]; then
    echo "Not uploading SSH key to GitHub since passwords are not loaded"
  else
    _kdbx_unlock
    echo "Sign in to GitHub via Chrome as $(_kdbx_show github \
      --attributes username)"
    _clip_until_continue "GitHub password copied" \
      _kdbx_show github --attributes password
    _clip_until_continue "GitHub TOTP code copied" _kdbx_show github --totp
    _clip_until_continue "SSH public key copied, add it to GitHub" \
      cat ~/.ssh/id_ed25519.pub
    # Remote is switched instead of recloning: a fresh clone would lose local
    # changes in ~/dotfiles
    git -C ~/dotfiles remote set-url origin \
      git@github.com:grigoryvp/dotfiles.git
    until git -C ~/dotfiles ls-remote origin >/dev/null; do
      _press_space "GitHub rejected the SSH key, fix it and press space"
    done
    # Kept until GitHub accepts the key: fixing it may need the key again
    _clip_clear
    touch ~/.ssh/.uploaded_to_github
  fi

  if [ -e ~/xi ]; then
    echo "Knowledge base already cloned"
  elif [ -e ~/.ssh/.uploaded_to_github ]; then
    if ! git clone git@github.com:grigoryvp/xi.git ~/xi; then
      echo "❌ Failed to clone ~/xi, aborting" >&2
      exit 1
    fi
  else
    echo "Not cloning knowledge base since ssh keys are not uploaded"
  fi

  if [ -e ~/tools ]; then
    echo "Tools already cloned"
  elif [ -e ~/.ssh/.uploaded_to_github ]; then
    if ! git clone git@github.com:grigoryvp/tools.git ~/tools; then
      echo "❌ Failed to clone ~/tools, aborting" >&2
      exit 1
    fi
  else
    echo "Not cloning tools since ssh keys are not uploaded"
  fi

  if [ -e ~/agents ]; then
    echo "Agents already cloned"
  elif [ -e ~/.ssh/.uploaded_to_github ]; then
    if ! git clone git@github.com:grigoryvp/agents.git ~/agents; then
      echo "❌ Failed to clone ~/agents, aborting" >&2
      exit 1
    fi
  else
    echo "Not cloning agents since ssh keys are not uploaded"
  fi

  _clone_skills

  printf '#!/bin/sh\n. ~/dotfiles/shell-cfg.sh\n' > ~/.bashrc
  printf '#!/bin/sh\n. ~/dotfiles/shell-cfg.sh\n' > ~/.zshrc
  printf '#!/bin/sh\n. ~/.bashrc\n' > ~/.bash_profile
  if ! [ -e ~/.hammerspoon ]; then
    mkdir ~/.hammerspoon
  fi
  ln -fs ~/dotfiles/hammerspoon/init.lua ~/.hammerspoon/init.lua

  # Use Claude as source-of-truth
  _link_dir ~/dotfiles/.claude ~/.claude
  # Per-PC settings, git-ignored and passed via the "claude" alias
  if ! [ -e ~/.claude/settings.local.json ]; then
    printf '{\n  "model": "opus",\n  "effortLevel": "medium"\n}\n' \
      > ~/.claude/settings.local.json
  fi
  # Seatbelt rejects a symlink in the writable visualizations path.
  if [ -L ~/.codex ]; then
    echo "❌ Migrate ~/.codex to a real directory before setup, aborting" >&2
    exit 1
  fi
  mkdir -p ~/.codex
  # Keep hooks in the user layer so Codex requires review via /hooks.
  if [ ! -e ~/.codex/hooks.json ] && [ ! -L ~/.codex/hooks.json ]; then
    ln -s ~/dotfiles/agents/hooks/codex.json ~/.codex/hooks.json || exit 1
  elif [ "$(readlink ~/.codex/hooks.json)" != "$HOME/dotfiles/agents/hooks/codex.json" ]; then
    echo "⚠️ Merge ~/dotfiles/agents/hooks/codex.json into existing ~/.codex/hooks.json" >&2
  fi
  _link_dir ~/dotfiles/.claude/commands ~/.codex/prompts
  for file in ~/.codex/AGENTS.md ~/.codex/user-config.toml; do
    if [ -e "$file" ] && ! [ -L "$file" ]; then
      mv "$file" "$file.backup-$(date +%Y%m%d%H%M%S)" || exit 1
    fi
  done
  ln -fs ~/dotfiles/.claude/CLAUDE.md ~/.codex/AGENTS.md
  _link_dir ~/dotfiles/.codex/rules ~/.codex/rules
  ln -fs ~/dotfiles/.codex/user-config.toml ~/.codex/user-config.toml
  sudo mkdir -p /etc/codex
  sudo ln -fs ~/dotfiles/.codex/user-config.toml /etc/codex/config.toml
  # Codex keeps its system skills in ~/.codex/skills and reads user ones from
  # ~/.agents/skills, filled by Skill Manager (specs/sm.spec.md).
  if [ -L ~/.codex/skills ]; then
    rm ~/.codex/skills
  fi
  mkdir -p ~/.agents/skills
  _link_dir ~/dotfiles/.gemini ~/.gemini

  ln -fs ~/dotfiles/.screenrc ~/.screenrc
  ln -fs ~/dotfiles/.gitattributes ~/.gitattributes
  ln -fs ~/dotfiles/.rubocop.yml ~/.rubocop.yml
  if ! [ -e ~/.config/lsd ]; then
    mkdir -p ~/.config/lsd
  fi
  ln -fs ~/dotfiles/lsd.config.yaml ~/.config/lsd/config.yaml
  if ! [ -e ~/.config/powershell ]; then
    mkdir -p ~/.config/powershell
  fi
  ln -fs ~/dotfiles/profile.ps1 ~/.config/powershell/profile.ps1
  if ! [ -e ~/Library/Application\ Support/iTerm2/Scripts ]; then
    mkdir -p ~/Library/Application\ Support/iTerm2/Scripts
  fi
  rm -f ~/Library/Application\ Support/iTerm2/Scripts/AutoLaunch
  ln -fs ~/dotfiles/iterm/Scripts/AutoLaunch \
         ~/Library/Application\ Support/iTerm2/Scripts/AutoLaunch
  _configure_keepassxc

  open -a Hammerspoon
  _press_space "Configure Hammerspoon, ENABLE ACCESSABILITY and press space"
  # Autostart
  hs -c "hs.autoLaunch(true)" >/dev/null

  echo "Configuring VSCode..."
  # VSCode bundles its own node that prints deprecation warnings to stderr
  NODE_NO_WARNINGS=1
  export NODE_NO_WARNINGS
  code --install-extension grigoryvp.language-xi >/dev/null
  code --install-extension grigoryvp.memory-theme >/dev/null
  code --install-extension grigoryvp.goto-link-provider >/dev/null
  code --install-extension grigoryvp.markdown-inline-fence >/dev/null
  code --install-extension grigoryvp.markdown-python-repl-syntax >/dev/null
  code --install-extension grigoryvp.markdown-pandoc-rawattr >/dev/null
  code --install-extension vscodevim.vim >/dev/null
  code --install-extension EditorConfig.EditorConfig >/dev/null
  code --install-extension emmanuelbeziat.vscode-great-icons >/dev/null
  code --install-extension esbenp.prettier-vscode >/dev/null
  code --install-extension formulahendry.auto-close-tag >/dev/null
  code --install-extension dnut.rewrap-revived >/dev/null
  code --install-extension streetsidesoftware.code-spell-checker >/dev/null
  code --install-extension streetsidesoftware.code-spell-checker-russian \
    >/dev/null
  code --install-extension mark-wiemer.vscode-autohotkey-plus-plus >/dev/null
  code --install-extension charliermarsh.ruff >/dev/null
  code --install-extension harrydowning.yaml-embedded-languages >/dev/null
  unset NODE_NO_WARNINGS
  VSCODE_DIR=~/Library/Application\ Support/Code/User
  mkdir -p "$VSCODE_DIR"
  ln -fs ~/dotfiles/vscode_keybindings.json "$VSCODE_DIR/keybindings.json"
  ln -fs ~/dotfiles/vscode_settings.json "$VSCODE_DIR/settings.json"
  ln -fs ~/dotfiles/vscode_tasks.json "$VSCODE_DIR/tasks.json"
  rm -rf "$VSCODE_DIR/snippets"
  ln -fs ~/dotfiles/vscode_snippets "$VSCODE_DIR/snippets"
  echo "VSCode configured"

  open /Applications/Karabiner-Elements.app
  _press_space "Add Karabiner to accessability and press space"
  # Entire config dir should be symlinked
  rm -rf ~/.config/karabiner 
  ln -fs ~/dotfiles/karabiner ~/.config/karabiner

  # Entire user data dir is symlinked; git tracks only plugins. Wox writes
  # in-memory state back on exit, so it must not run during the swap.
  _wox_quit
  mkdir -p ~/.wox
  _link_dir ~/dotfiles/wox ~/.wox/wox-user

  _configure_wox
  # The launch agent Wox writes for its own autostart names the .app bundle as
  # the program, which launchd cannot run (exit 78)
  _add_login_item Wox /Applications/Wox.app
  open -a Wox

  if [ -n "$use_telemost" ]; then
    _configure_telemost
  fi
  _configure_vlc
  _install_obs_shaderfilter
  _configure_obs

  _write_env_secrets
  if [ -n "$use_couchdb" ]; then
    _configure_couchdb
    # Peers for the sync are found via Tailscale
    if [ -n "$use_tailscale" ]; then
      _serve_tcp CouchDB 5984
      _configure_couchdb_sync
    fi
  fi
  if [ -n "$use_etcd" ]; then
    # Members of the cluster are found and talk via Tailscale
    if [ -n "$use_tailscale" ]; then
      _serve_tcp etcd 2379 2380
      _configure_etcd
    else
      echo "⚠️ etcd is installed but not configured: it needs Tailscale"
    fi
  fi
  if [ -n "$use_couchdb" ]; then
    _configure_periodic
  else
    echo "Periodic tasks not configured: they need CouchDB"
  fi
  _configure_mcp_tg
  if [ -n "$use_sketch" ]; then
    _configure_sketch
  fi
  if [ -n "$use_anki" ]; then
    _configure_anki
  fi
  _install_1mcp
  _configure_1mcp

  # Close any preferences so settings are not overwritten.
  osascript -e 'tell application "System Preferences" to quit'
  # Show hidden files, folders and extensions.
  chflags nohidden ~/Library
  defaults write com.apple.finder AppleShowAllFiles YES
  defaults write -g AppleShowAllExtensions true
  # Keep folders on top while sorting by name in Finder.
  defaults write com.apple.finder _FXSortFoldersFirst true
  # Change extension without a warning.
  defaults write com.apple.finder FXEnableExtensionChangeWarning false
  # Do not create .DS_Store on removable media and network.
  defaults write com.apple.desktopservices DSDontWriteNetworkStores true
  defaults write com.apple.desktopservices DSDontWriteUSBStores true
  # Do not verify disk images
  defaults write com.apple.frameworks.diskimages skip-verify true
  defaults write com.apple.frameworks.diskimages skip-verify-locked true
  defaults write com.apple.frameworks.diskimages skip-verify-remote true
  # Show Finder path and status bars.
  defaults write com.apple.finder ShowPathbar true
  defaults write com.apple.finder ShowStatusBar true
  # List view for all Finder windows by default
  defaults write com.apple.finder FXPreferredViewStyle -string "Nlsv"
  # Disable empty trash warning
  defaults write com.apple.finder WarnOnEmptyTrash false
  # Enable keyboard repeat, need to restart after that.
  defaults write -g ApplePressAndHoldEnabled false
  defaults write NSGlobalDomain KeyRepeat -int 2
  defaults write NSGlobalDomain InitialKeyRepeat -int 15
  # Use F1..F12 as plain function keys, media control needs "fn"
  defaults write -g com.apple.keyboard.fnState -bool true
  _disable_keyboard_backlight
  # Prevent OS from changing text being entered.
  defaults write -g NSAutomaticCapitalizationEnabled false
  defaults write -g NSAutomaticDashSubstitutionEnabled false
  defaults write -g NSAutomaticPeriodSubstitutionEnabled false
  defaults write -g NSAutomaticQuoteSubstitutionEnabled false
  defaults write -g NSAutomaticSpellingCorrectionEnabled false
  # Max touchpad speed that can be set via GUI, cli can go beyond than.
  defaults write -g com.apple.trackpad.scaling 3
  # Switch off typing disable while trackpad is in use.
  defaults write com.apple.applemultitouchtrackpad TrackpadHandResting -int 0
  # Save to disk instead of iCloud by default.
  defaults write NSGlobalDomain NSDocumentSaveNewDocumentsToCloud false
  # Input languages and locale
  defaults write -g AppleLanguages -array "en" "ru" "ja"
  defaults write -g AppleLocale -string "en_RU"
  # Notion Calendar desktop ignores the "week start" setting and takes the
  # first weekday from the app locale; "en" resolves to Sunday-first en-US.
  defaults write com.cron.electron AppleLanguages -array "en-GB"
  _configure_input_sources
  # Instant dock auto hiding
  defaults write com.apple.dock autohide true
  defaults write com.apple.dock autohide-delay -float 0
  defaults write com.apple.dock autohide-time-modifier -float 0
  # No recent apps in dock
  defaults write com.apple.dock show-recents false
  # Require password
  defaults write com.apple.screensaver askForPassword -int 1
  defaults write com.apple.screensaver askForPasswordDelay -int 0
  _configure_mail
  _configure_preview
  # Don't auto-show dock on mouse hover (m1-slash instead)
  defaults write com.apple.dock autohide-delay -float 999999
  # Change slow "Genie" dock minimize animation to fast "Scale"
  defaults write com.apple.dock "mineffect" -string "scale" && killall Dock
  # Disable "animate opening applications"
  defaults write com.apple.dock launchanim -bool false
  # Disable "show suggested and recent applications in Dock"
  defaults write com.apple.dock show-recents -bool false
  # Disable Mission Control "hot corners" (they trigger accidentally a lot)
  defaults write com.apple.dock wvous-tl-corner -int 0
  defaults write com.apple.dock wvous-tr-corner -int 0
  defaults write com.apple.dock wvous-bl-corner -int 0
  defaults write com.apple.dock wvous-br-corner -int 0
  # Auto-hide dock to get more vertical space (everything is on hotkeys)
  defaults write com.apple.dock autohide -bool true
  # Battery and network state are shown by the Hammerspoon menu bar item
  # instead. 8 is what Settings/Control Center writes for "Don't Show in Menu
  # Bar"; the "NSStatusItem Visible ..." keys of older macOS are ignored now.
  defaults -currentHost write com.apple.controlcenter Battery -int 8
  defaults -currentHost write com.apple.controlcenter WiFi -int 8
  # Now Playing pops up for any media, including video in a browser.
  defaults -currentHost write com.apple.controlcenter NowPlaying -int 8
  # The "System & App Protection Override" indicator of apps tapping keyboard
  # and mouse is a wide Live Activity pill; with Live Activities off for its
  # agent it is a plain icon. Settings lists the switch only after it's set.
  defaults write com.apple.liveactivitiesd AppAuthorizationRecords \
    -dict-add com.apple.accessibility.AXVisualSupportAgent -bool false
  # Spotlight is not a Control Center module and keeps its own domain and key
  defaults -currentHost write com.apple.Spotlight MenuItemHidden -int 1
  killall ControlCenter 2>/dev/null || true
  # Mute alerts
  osascript -e "set volume alert volume 0"
  # Mute volume change feedback
  defaults write -g "com.apple.sound.beep.feedback" -bool false
  # Disable power attach chime
  defaults write com.apple.PowerChime ChimeOnNoHardware -bool true
  killall PowerChime >/dev/null 2>&1
  # Disable screen saver (manually turn off screen by locking the laptop)
  defaults -currentHost write com.apple.screensaver idleTime -int 0
  _set_background

  # Disable caps lock alongside its hardware light indicator. Key itself
  # is used as meta by Karabiner. This option is available in Settings under
  # Keyboard/Keyboard Shortcuts/Modifier Keys/Caps Lock.
  # NOTE: Change is not displayed in GUI settings, but works!
  hidutil property --set '{
    "UserKeyMapping": [{
      "HIDKeyboardModifierMappingSrc": 0x700000039,
      "HIDKeyboardModifierMappingDst":0x0}]}' > /dev/null

  # Free cmd+space for Wox by disabling the Spotlight search shortcut
  _symbolic_hotkey 64 false 32 49 1048576   # cmd+space

  # Notification Center
  _symbolic_hotkey 163 true 92 42 1179648   # shift+cmd+backslash

  # Reload hotkeys so the change applies without a re-login
  sysadmin=/System/Library/PrivateFrameworks/SystemAdministration.framework
  "$sysadmin/Resources/activateSettings" -u

  _configure_dock_tiles

  # Apply changes
  killall SystemUIServer 2>/dev/null || true

  kdbx_pass=
  echo "✅ configuration complete"
  # Last, otherwise lost in the output above
  if [ -n "$use_etcd" ] && [ -n "$use_tailscale" ]; then
    PATH="/opt/homebrew/bin:$PATH" sh ~/dotfiles/etcd-sync.sh check
  fi
}

if [ "$1" = "--test" ]; then
  test
else
  configure
fi
