# My Win and MacOS box auto config

## Windows install

```ps1
winget install --silent Microsoft.PowerShell # asks elevation IN BACKGROUND
```

Relaunch terminal, continue with `Elevated PowerShell`:

```ps1
$repo_url = "https://raw.githubusercontent.com/grigoryvp/dotfiles"
$url = "$repo_url/master/configure_win.ps1"
# 'Invoke-Expression' instead of 'iex' since 'iex' is removed by profile.ps1
Invoke-WebRequest $url -OutFile ./configure.ps1
Set-ExecutionPolicy Unrestricted -Scope CurrentUser
./configure.ps1
```

Follow instructions for post-configuration.

```sh
sudo apt update
# pyenv build dependencies
sudo apt install make build-essential libssl-dev zlib1g-dev libbz2-dev libreadline-dev libsqlite3-dev wget curl llvm libncursesw5-dev xz-utils tk-dev libxml2-dev libxmlsec1-dev libffi-dev liblzma-dev
# For the cd aliases from bookmarks.json
sudo apt install yq
printf '. /mnt/c/Users/user/dotfiles/shell-cfg.sh\n' >> ~/.bashrc
printf '#!/bin/sh\n. /mnt/c/Users/user/dotfiles/shell-cfg\n' > ~/.zshrc
printf '[include]\npath = /mnt/c/Users/user/dotfiles/git-cfg.toml\n' > ~/.gitconfig
mkdir -p ~/.config/lsd/
cp /mnt/c/Users/user/dotfiles/.gitattributes ~/.gitattributes
cp /mnt/c/Users/user/dotfiles/lsd.config.yaml ~/.config/lsd/config.yaml
git clone https://github.com/michaeldfallen/git-radar ~/.git-radar
git clone https://github.com/pyenv/pyenv.git ~/.pyenv
git clone https://github.com/pyenv/pyenv-virtualenv.git ~/.pyenv/plugins/pyenv-virtualenv
# Reload shell
pyenv install 3.12.2
pyenv global 3.12.2
pip install --upgrade pip
```

## Linux (Fedora, GNOME)

```sh
sh -c "$(curl -fsSL https://raw.githubusercontent.com/grigoryvp/dotfiles/HEAD/configure_linux.sh)"
# Server without GUI
sh -c "$(curl -fsSL https://raw.githubusercontent.com/grigoryvp/dotfiles/HEAD/configure_linux.sh)" sh --server
```

## OSX

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/grigoryvp/dotfiles/HEAD/configure_macos.sh)"
# Install Trello from App Store
# Enable KeePass Chrome integration and connect Chrome to the correct DB
# Command-drag-out menu icons except clock (until the "x" mark appears)
# For iTerm2 settings (rest via iterm/Scripts/AutoLaunch/settings.py)
# * Check the "Enable Python API" in /General/Magic
# * Install Python runtime via Scripts/Manage/Install Python Runtime
# In "Settings/Dock":
# * Minimize windows into application icon
# In "Settings/Displays":
# * Turn off "automatically adjust brightness"
# In "Settings/Sound":
# * Disable startup sound
# * Mute interface sound effects
# In "Settings/Privacy & Security"
# * Add iTerm2 to "App Management" (for brew to update apps)
# * Disable "Apple Intelligence Report"
# In "Settings/Lock Screen":
# * Require password immediately after screen is locked
# In "Settings/Keyboard/Shortcuts":
# * Disable input source shortcuts in "Input sources"
# * Remove "⇧⌘/" app shortcut from "App Shortcuts"
# * Add "⌘W" to "Close Tab" for "Safari" app shortcut
# * Add "⌥⇧⌘V" to "Paste and Match Style" for "Telegram" app shortcut
# * Enable F-keys in "Function Keys"
# * Disable caps in "Modifier Keys"
# In "Settings/Trackpad/More gestures":
# * Disable gestures
# For Telegram settings
# * Disable all animations in Battery and Animations → Power saving
# * Check /Chat Settings/Send with Cmd+Enter
# For DoubleCommander settings
# * Disable all confirmations in "/File operations/confirmation"
# * In /Files views/extra
#   * Enable "move down"
#   * Disable "square brackets"
# * In /Files views/Columns/Custom columns
#   * Change GETFILENAMENOEXT to GETFILENAME
#   * Delete the "ext" and "attr" columns
# For Zoom settings:
# * Enable "Always show controls" in "/General"
# * Disable "Add to menu bar" in "/General"
# * Enable "copy link" in "/General"
# * Enable HD, set 49 participants, disable mirror in "/Video"
# * Start meeting, share screen, allow screen sharing, enable green
#   menubar reactions and disable them (requires reboot)
# For OBS settings
# * Turn off /Advanced/General/Show warning on exit
# * Set output as "fragmented mp4" in /Output/Recording
# For Mimestream settings
# * Set delete key to "trash" in /General
# * Disable "play sounds" in /General
# For Discord settings
# * Disable all notification sounds in /Notifications
# Remove all widgets and add "Note" as widget
# Switch Lunar to "manual mode" so it will not mess with brightness
# Add 'block in on en0' for '/etc/pf.conf'
# Login all chrome profiles and name them 01, 02, 03 etc
# Disable local network checks in chrome://flags/
# Configure ChatGPT for autostart and "dock only" icon.
# Add KeyLights, blue temp, 90% back, 40% front
# Import OBS Scenes
# Store: Xcode, Amphetamine, Windows App, PowerPoint, Pixelmator
# Install Parallels Desktop
# Install https://onekey.so/download/
# Install https://tonkeeper.com/pro
# phpenv install 8.0.9 # https://github.com/phpenv/phpenv/issues/90
# phpenv global 8.0.9 # https://github.com/phpenv/phpenv/issues/90
# For old macOS versions:
# * Disable welcome screen guest user in "Preferences/Users & Groups"
# * Add 'karabiner_grabber', 'karabiner_observer',
#   'karabiner_console_user_server' into "Accessibility"
# * Install https://d11yldzmag5yn.cloudfront.net/prod/4.4.53909.0617/Zoom.pkg
# * iTunes/Preferences/Devices/Prevent from syncing automatically
```

## Agent hooks

Claude Code and Codex share `agents/hooks/bash.py`. Claude Code can ask
for confirmation. Codex blocks commands that require confirmation and
leaves other permitted commands to its usual approval rules.

On macOS, `configure_macos.sh` links `agents/hooks/codex.json` to
`~/.codex/hooks.json`. Merge the hooks manually if that file already
exists. Review both commands in Codex with `/hooks` before using them.
Both clients use `.claude/hooks/notify.py` for permission notifications.

Move any previously imported `.codex/hooks.json` and `.codex/hooks/`
out of the checkout after checking for local edits. Codex can load both
project and user hooks in trusted projects.

## Login agents

The [local MCP servers](specs/mcp.spec.md) for image preview, microphone
capture and audio playback live in `agents/mcp/`. The [1mcp gateway](specs/1mcp.spec.md) uses
`1mcp/mcp.json`. After moving the servers, rerun `configure_macos.sh` to
rewrite and reload the launch agent with both directories on its `PATH`.

Select the server tags each client needs when signing in. The OAuth
consent page asks for the `admin` password.

```sh
security find-generic-password -s 1mcp-admin -a admin -w
```

```sh
# Direct connections from before the gateway
claude mcp add --transport http --scope user 1mcp http://127.0.0.1:3050/mcp
security find-generic-password -s 1mcp-admin -a admin -w | pbcopy
claude mcp login 1mcp
# configure_macos.sh already registers 1mcp for Codex
codex mcp login 1mcp
# Sign in with "/mcp" inside agy
agy mcp add 1mcp http://127.0.0.1:3050/mcp
```

## Todo

* Ignore subsequent "down" events on buttons that emulate mouse buttons.
* Implement "go-to-background" Ctrl-D via PS keyboard hook.
* Move text insert into copyq.

## License

The following licensing applies to My windows box automatic configuration:
Attribution-NonCommercial-NoDerivatives 4.0 International
(CC-BY-NC-ND-4.0). For more information go to
[https://creativecommons.org/licenses/by-nc-nd/4.0/](https://creativecommons.org/licenses/by-nc-nd/4.0/)
