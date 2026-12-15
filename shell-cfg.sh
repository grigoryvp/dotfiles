#!/usr/bin/env sh
# coding:utf-8 vi:et:ts=2

# Some tools like VSCode tend to spawn subshells like "zsh -c -l". On macOS
# zsh will source /etc/zprofile which runs /usr/libexec/path_helper and
# REORDERS $PATH, moving "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# in the beginning. For pyenv/rbenv/etc to work correctly they should be
# in $PATH before default path, so we need to also reorder for each
# invocation of zsh and each execution of this script.
start_path_with() {
  if ! [ -e $1 ]; then
    return
  fi
  NEW_PATH=""
  for PATH_LINE in $(echo $PATH | tr ":" "\n"); do
    if [ "$PATH_LINE" != "$1" ]; then
      if [ -n "$NEW_PATH" ]; then
        NEW_PATH=$NEW_PATH:$PATH_LINE
      else
        NEW_PATH=$PATH_LINE
      fi
    fi
  done
  PATH=$1:$NEW_PATH
  unset NEW_PATH
}

# bash/zsh portable way to encode "Escape" character.
PS_ESC=$(printf '\033')
# Don't show git in PS by default, it conflicts with the "g" alias.
PS_GIT_ON=

if [ -n "$ZSH_VERSION" ]; then
  # Colors should be escaped for correct length calculation.
  PS_K="%{${PS_ESC}[30;47m%}"
  PS_W="%{${PS_ESC}[37;49m%}"
  PS_R="%{${PS_ESC}[31;49m%}"
  PS_G="%{${PS_ESC}[32;49m%}"
  PS_B="%{${PS_ESC}[34;49m%}"
  PS_Y="%{${PS_ESC}[33;49m%}"
  PS_M="%{${PS_ESC}[35;49m%}"
  PS_C="%{${PS_ESC}[36;49m%}"
  PS_N="%{${PS_ESC}[0m%}"
  PS_WORKDIR="%~"
  PS_DOLLAR="$"
  # Substring re-interpolation.
  setopt promptsubst
  # Do not display "no matches found" error for blobs
  setopt +o nomatch
  # Always complete files, even if app-specific completion don't says so
  zstyle ':completion:*' completer _complete _ignored _files
elif [ -n "$BASH_VERSION" ]; then
  # Colors should be escaped for correct length calculation.
  PS_K="\\[${PS_ESC}[30;47m\\]"
  PS_W="\\[${PS_ESC}[37;49m\\]"
  PS_R="\\[${PS_ESC}[31;49m\\]"
  PS_G="\\[${PS_ESC}[32;49m\\]"
  PS_B="\\[${PS_ESC}[34;49m\\]"
  PS_Y="\\[${PS_ESC}[33;49m\\]"
  PS_M="\\[${PS_ESC}[35;49m\\]"
  PS_C="\\[${PS_ESC}[36;49m\\]"
  PS_N="\\[${PS_ESC}[0m\\]"
  PS_WORKDIR="\\W"
  PS_DOLLAR="\\\$"
else
  echo "Unsupported shell"
fi

# Load global env variables, if any
if [ -f ~/.env ]; then
  set -a
  source ~/.env
  set +a
fi

# Disable terminal/ssh freeze with C-S:
stty -ixon
# Don't create |.pyc| files while executing python code from console.
export PYTHONDONTWRITEBYTECODE=1
# Dont' collect Next.js telemetry data
export NEXT_TELEMETRY_DISABLED=1

# Rust 'install' places binaries here
start_path_with ~/.cargo/bin
# pipx installs binaries here
start_path_with ~/.local/bin
# For custom nodejs build (ubuntu have old one in repository)
start_path_with ~/.local/nodejs/bin
# git can clone from repos without certificates.
export GIT_SSL_NO_VERIFY=true
# 256-colors in terminal for apps that knows how to use it.
export TERM=xterm-256color
# Used by apps to launch text editor.
export EDITOR=vim
# Required for VIM, otherwise it will start creating dirs names '$TMP'.
if [ -z $TMP ]; then
  export TMP=~/tmp
fi
if [ -z $TEMP ]; then
  export TEMP=~/tmp
fi
# gnome-ssh-askpass don't work.
unset SSH_ASKPASS
# make less display ASCII colors, quit if one screen and don't clear
# screen after it quits.
export LESS="-R -F -X"
# Don't display lein root warning while using in docker
export LEIN_ROOT=true

# For docker containers where they are not set
export LANG="en_US.UTF-8"
export LANGUAGE="en_US:en"
export LC_ALL="en_US.UTF-8"

# Switchable truecolor for VIM, on by default
export TRUECOLOR="1"

# Always install dependencies in .venv for poetry.
export POETRY_VIRTUALENVS_IN_PROJECT="1"
# Always install dependencies in .venv for pipenv.
export PIPENV_VENV_IN_PROJECT="1"
# Do not lock dependencies (very slow).
export PIPENV_SKIP_LOCK="1"

# Caprover default branch
export CAPROVER_DEFAULT_BRANCH=main

# macOS?
if [ "$(uname)" = "Darwin" ]; then
  # Add color to |ls| output
  export CLICOLOR=1
  # Better 'ls' output colors.
  export LSCOLORS=Exfxcxdxbxegedabagacad
  # For django 'syncdb' command to work.
  export LC_ALL=en_US.UTF-8

  # custom svn
  start_path_with /opt/subversion/bin

  # MacOS Apple Silicon homebrew installed?
  if [ -e /opt/homebrew/bin/brew ]; then
    eval $(/opt/homebrew/bin/brew shellenv)
    start_path_with "/opt/homebrew/bin"
    start_path_with "/opt/homebrew/sbin"
  fi

  # custom mongo installed?
  MONGOAPP=~/Applications/MongoDB.app
  MONGOBINDIR=$MONGOAPP/Contents/Resources/Vendor/mongodb
  if [ -e $MONGOBINDIR/mongo ]; then
    alias mongo=$MONGOBINDIR/mongo
    alias mongodump=$MONGOBINDIR/mongodump
    alias mongorestore=$MONGOBINDIR/mongorestore
  fi

  # Will write to stderr if Java is not installed
  export JAVA_HOME=$(/usr/libexec/java_home 2>/dev/null)
  # brew install android-commandlinetools
  export ANDROID_HOME=/opt/homebrew/share/android-commandlinetools
  # Installed here by 'brew install michaeldfallen/formula/git-radar'
  if [ "$SHELL" = "/bin/zsh" ]; then
    export RADAR_CMD='$(git-radar --zsh --fetch)'
  else
    export RADAR_CMD='$(git-radar --bash --fetch)'
  fi

  # completion via suggestions
  BREW_DIR="/opt/homebrew/share"
  ZSH_PLUGIN="zsh-autosuggestions"
  if [ -e "$BREW_DIR/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh" ]; then
    . "$BREW_DIR/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh"
  fi
  ZSH_PLUGIN="zsh-syntax-highlighting"
  if [ -e "$BREW_DIR/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh" ]; then
    . "$BREW_DIR/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh"
  fi

  camera() {
    # Front camera
    echo "\nFRONT"
    uvc-util -V 0x046d:0x0893 -g brightness
    uvc-util -V 0x046d:0x0893 -g sharpness
    uvc-util -V 0x046d:0x0893 -g contrast
    uvc-util -V 0x046d:0x0893 -g saturation
    uvc-util -V 0x046d:0x0893 -s auto-focus=false
    #./uvc-util -L 0x00240000 -g auto-focus
    uvc-util -V 0x046d:0x0893 -s focus-abs=0
    #./uvc-util -L 0x00240000 -g focus-abs
    uvc-util -V 0x046d:0x0893 -s auto-white-balance-temp=false
    #./uvc-util -L 0x00240000 -g auto-white-balance-temp
    uvc-util -V 0x046d:0x0893 -s white-balance-temp=6000
    #./uvc-util -L 0x00240000 -g white-balance-temp
    uvc-util -V 0x046d:0x0893 -s auto-exposure-mode=1
    #./uvc-util -L 0x00240000 -g auto-exposure-mode
    uvc-util -V 0x046d:0x0893 -s exposure-time-abs=400
    #./uvc-util -L 0x00240000 -g exposure-time-abs
    uvc-util -V 0x046d:0x0893 -s gain=20
    #./uvc-util -L 0x00240000 -g gain
    uvc-util -V 0x046d:0x0893 -g backlight-compensation
    uvc-util -V 0x046d:0x0893 -g zoom-abs
    uvc-util -V 0x046d:0x0893 -g power-line-frequency
    uvc-util -V 0x046d:0x0893 -g auto-exposure-priority
    uvc-util -V 0x046d:0x0893 -g roll-abs
  }

else
  # Remap caps lock to backspace.
  # gsettings set org.gnome.desktop.input-sources xkb-options "['caps:backspace']"

  # FIXME: Seems not persisting on Ubuntu, need to check why.
  # setterm -background black -foreground white

  # GTK_IM_MODULE is set to 'xim' in ubuntu, lots of GTK errors in chrome.
  # Disable disk cache so multiple chrome instances will not kill HDD.
  CHROME_BIN=/opt/google/chrome/chrome
  alias chrome='GTK_IM_MODULE="" $CHROME_BIN --disk-cache-size=10000000'

  # android studio
  start_path_with ~/.local/android-studio/bin

  if [ -e /usr/java/latest ]; then
    # Official SDK symlinks this to lates install.
    export JAVA_HOME=/usr/java/latest
  fi

  export RADAR_CMD='$(~/.git-radar/git-radar --bash --fetch)'

  # completion via suggestions; ~/.bashrc also sources this file
  if [ -n "$ZSH_VERSION" ]; then
    for ZSH_PLUGIN in zsh-autosuggestions zsh-syntax-highlighting; do
      if [ -e "/usr/share/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh" ]; then
        . "/usr/share/$ZSH_PLUGIN/$ZSH_PLUGIN.zsh"
      fi
    done
  fi
fi

if [ -e ~/.rvm/scripts/rvm ]; then
  source ~/.rvm/scripts/rvm
fi

# View markdown from clipboard
alias vmd='pbpaste | glow -p -'

# Claude Code reads ~/.claude/settings.local.json only as project settings of
# ~/dotfiles, so per-PC settings are passed explicitly
if [ -f ~/.claude/settings.local.json ]; then
  alias claude="claude --settings $HOME/.claude/settings.local.json"
fi

# git aliases
alias g=git

# kubernetes aliases
alias k=kubectl

# svn aliases
alias svl='svn log'
alias svs='svn stat'
alias svc='svn commit -m'
svd() {
  svn diff --diff-cmd colordiff $@ | less -R
}

# "HOST HOME" for Windows "home" on WSL
if [ -e /proc/sys/fs/binfmt_misc/WSLInterop ]; then
  HHOME=$(wslpath $(cmd.exe /C "echo %USERPROFILE%" 2>/dev/null))
  # Remove '\r' from the end of the 'cmd.exe' output
  export HHOME=$(echo $HHOME | tr -d '\r')
else
  export HHOME=~
fi

# cd aliases for wsl-mac-nix consistency
alias cdh="cd ${HOME}"
alias cdd="cd ${HOME}/Documents"
alias cdx="cd ${HOME}/.xi"
alias cdc="cd ${HHOME}/dotfiles"
alias cds="cd ${HHOME}/skills"
alias cdg="cd ${HHOME}/git"
alias cdhh="cd ${HHOME}"

# Wox keeps settings in SQLite; sync only the rows listed here via
# wox-settings.sql. WOX_CFG_KEYS holds "plugin_id:key" pairs from the
# plugin_settings table, WOX_CFG_WOX_KEYS holds keys of the wox_settings table.
WOX_CFG_KEYS="979d6363-025a-4f51-88d3-0b04e9dc56bf:Disabled 5f815d98-27f5-488d-a756-c317ea39935b:Disabled a48dc5f0-dab9-4112-b883-b68129d6782b:Disabled 95d041d3-be7e-4b20-8517-88dda2db280b:Disabled 1af58721-6c97-4901-b291-620daf08d9c9:Disabled 8f68a760-86a0-46a9-b331-58dcaf091daa:Disabled 78fc701b-a87e-4d5f-a7f2-13cbad9f7d1d:Disabled b8f3d4e5-6c7a-4b9c-8d1e-2f3a4b5c6d7e:Disabled 6cde8bec-3f19-44f6-8a8b-d3ba3712d04e:Disabled 8a4b5c6d-7e8f-9a0b-1c2d-3e4f5a6b7c8d:Disabled a9cfd85a-6e53-415c-9d44-68777aa6323d:Disabled c9910664-1c28-47ae-bad6-e7332a02d471:Disabled"
WOX_CFG_WOX_KEYS="OnboardingFinished EnableAnonymousUsageStats EnableAutoUpdate EnableAutoBackup ShowTray
  LaunchMode StartPage HideOnLostFocus HideOnStart
  EnableAutostart@windows EnableAutostart@darwin SelectionHotkey@windows
  SelectionHotkey@darwin SelectionHotkey@linux HolidayDecorations
  IgnoredDoctorChecks EnableGlance ThemeId"
WOX_CFG_DB="${HOME}/.wox/wox-user/wox.db"
WOX_CFG_SQL="${HOME}/dotfiles/wox-settings.sql"
wox-cfg-export() {
  {
    echo "-- Generated by wox-cfg-export; apply with wox-cfg-import."
    # $(...) is word-split in zsh too, a bare $VAR is not
    for key in $(echo "$WOX_CFG_WOX_KEYS"); do
      sqlite3 "$WOX_CFG_DB" ".mode insert wox_settings" \
        "select key, value from wox_settings where key='${key}';"
    done
    for pair in $(echo "$WOX_CFG_KEYS"); do
      sqlite3 "$WOX_CFG_DB" ".mode insert plugin_settings" \
        "select plugin_id, key, value from plugin_settings
         where plugin_id='${pair%%:*}' and key='${pair#*:}';"
    done
  } | sed 's/^INSERT INTO/INSERT OR REPLACE INTO/' > "$WOX_CFG_SQL"
}
wox-cfg-import() {
  sqlite3 "$WOX_CFG_DB" < "$WOX_CFG_SQL" && echo "Restart Wox to apply."
}

# Python virtual environment; built-in 'venv' instals old bundled 'pip'.
alias vec="python3 -m virtualenv .venv"
alias vea=". .venv/bin/activate"
alias ved="deactivate"
alias ver="rm -rf .venv"

# Rails virtual environment
alias buc="bundle init"
alias bui="bundle install"
alias bua="bundle add"
alias buad="bundle add --group development test"
alias bue="bundle exec"
alias bur="bue ruby"
alias buk="bue rake"
alias bus="bue rails"
busg() {
  bus generate $@ --no-helper --no-test-framework --no-template-engine
}
alias busgc="busg controller"
alias busgm="busg model"

#  Old Python virtual environment with poetry
alias poc="poetry init --no-interaction"
alias poi="poetry install"
alias poa="poetry add"
alias por="poetry run"
alias pop="poetry run python3"
alias pom="poetry run python3 manage.py"
alias pos="poetry run python3 manage.py runserver"

#  Python virtual environment
alias uvc="uv init"
alias uvi="uv sync"
alias uva="uv add"
alias uvr="uv run"
alias uvp="uv run python"
alias uvm="uvr manage.py"
alias uvs="uvr manage.py runserver"

#  Hammerspoon
alias hsr="hs -c 'hs.reload()'"

#  Reopen in the existing vscode window
alias c="code -r"

buss() {
  if [ -e ./bin/dev ]; then
    ./bin/dev
  else
    bundle exec rails server
  fi
}

# docker aliases
dmg() {
  if [ -z "$1" ]; then
    docker-machine env -u >~/tmp/docker-machine-env
  else
    docker-machine env $1 >~/tmp/docker-machine-env
  fi
  eval $(cat ~/tmp/docker-machine-env)
}
di() {
  echo -n '{{.Name}}' > ~/tmp/di-format
  echo -n ' on {{.OperatingSystem}}' >> ~/tmp/di-format
  echo -n ' running docker {{.ServerVersion}}' >> ~/tmp/di-format
  docker info -f "$(cat ~/tmp/di-format)"
}
alias dsl='docker service ls'
alias dsi='docker service inspect --pretty'

# Always run tox in quiet mode, it spams a lot of useless info by default.
alias tox='tox -q'

# For windows consistensy
alias rmf='rm -rf'

# Single source of truth for globs hidden by 'll', shared with lsd.
LS_IGNORE_CFG="${HOME}/dotfiles/lsd.config.yaml"
my_list() {
  if [ -e /opt/homebrew/bin/lsd ]; then
    /opt/homebrew/bin/lsd "$@"
  elif [ -e /usr/local/bin/eza ]; then
    /usr/local/bin/exa \
      -l \
      -a \
      --group-directories-first \
      --ignore-glob "$(yq '.["ignore-globs"] | join("|")' "$LS_IGNORE_CFG")" \
      "$@"
  else
    IGNORED_COUNT=0
    # OSX does not support advanced keys
    if [ "$(uname)" != "Darwin" ]; then
      ALL_COUNT=$(ls -A "$@" | wc -l)
      # Prepend "-I <glob>" to the args; a here-doc keeps the loop in the
      # current shell, so 'set' changes our positional parameters.
      while IFS= read -r CUR; do
        set -- -I "$CUR" "$@"
      done <<EOF
$(yq '.["ignore-globs"][]' "$LS_IGNORE_CFG")
EOF
      IGNORED_COUNT=$((ALL_COUNT - $(ls -A "$@" | wc -l)))
      LS_ARG_COLOR="--color"
      LS_ARG_GROUP="--group-directories-first"
    fi
    # Due to LESS options this will pass-through on one screen.
    # -l: One column by default, as in powershell.
    # -h: Human-readable sizes.
    # -A: Show all files except special '.' and '..'.
    # -F: Append indicators.
    # --color: Color output for linux (CLICOLOR for OSX).
    # --group-directories-first: Show dirs first.
    # "$@": "-I <glob>" pairs followed by user args, quoted so
    # "ll Visual\ Studio\ 2015" will work.
    ls \
      -l \
      -h \
      -A \
      -F \
      ${LS_ARG_COLOR} \
      ${LS_ARG_GROUP} \
      "$@" \
      | less
    if [ "$IGNORED_COUNT" -gt 0 ]; then
      echo "${IGNORED_COUNT} items ignored"
    fi
  fi
}
alias ll=my_list
alias ff=ag

_prompt_command() {
  PS_EXIT="$?"
  export PS1="${PS_N}${PS_W}${PS_WORKDIR} ${PS_N}"
  if [ -n "$PS_GIT_ON" ]; then
    if [ -d ~/.git-radar ] || which git-radar >/dev/null; then
      #! Spaces before optional changes and before next prompt part.
      export GIT_RADAR_FORMAT="git:%{branch}%{local}%{ :changes} "
      export PS1="${PS1}${PS_G}${RADAR_CMD}${PS_N}"
    fi
  fi
  if [ -n "${DOCKER_MACHINE_NAME}" ]; then
    export PS1="${PS1}${PS_M}{${DOCKER_MACHINE_NAME}} ${PS_N}"
  fi
  if [ -n "${VIRTUAL_ENV}" ]; then
    export PS1="${PS1}🐍 "
  fi
  export PS1="${PS1}(${PS_C}${PS_EXIT}${PS_N}) "
  export PS1="${PS1}${PS_Y}${PS_DOLLAR} ${PS_N}"
}
export PROMPT_COMMAND=_prompt_command
# ZSH alternative to "PROMPT_COMMAND"
precmd() {
  eval "$PROMPT_COMMAND"
}

psgiton() {
  export PS_GIT_ON=1
  psupdate
}

psgitoff() {
  export PS_GIT_ON=
  psupdate
}

freqdown() {
  sudo cpupower frequency-set --min 2.4Ghz --max 2.4ghz
}

# Simple HTTP server in current dir.
srv() {
  if [ _"$1" != _"" ] && [ _"$1" != _"-s" ]; then
    if echo $@ | grep -- -s > /dev/null; then
      (cd $1 && php -S 0.0.0.0:80 >/dev/null 2>/dev/null)
    else
      (cd $1 && php -S 0.0.0.0:80)
    fi
  else
    if echo $@ | grep -- -s > /dev/null; then
      php -S 0.0.0.0:80 >/dev/null 2>/dev/null
    else
      php -S 0.0.0.0:80
    fi
  fi
}

pp() {
  ping -i 0.2 1.1.1.1
}

mcd() {
  mkdir "$1"
  cd "$1"
}

pptx-to-pdf() {
  soffice --headless --convert-to pdf --outdir "$(dirname "$1")" "$1"
}

# Load opam, if installed
if [ -d $HOME/.opam ]; then
  eval "$(opam env)"
fi

# Activate mise, if installed
if which mise >/dev/null 2>&1; then
  eval "$(mise activate zsh)"
fi

# For tools installed via "go install" to be on path. After mise activation,
# so GOPATH comes from the mise-managed go.
if which go >/dev/null 2>&1; then
  start_path_with $(go env GOPATH)/bin
fi

# Activate fzf, if installed
if which fzf >/dev/null 2>&1; then
  source <(fzf --zsh)
  bindkey -r '^T'
  for m in emacs viins vicmd; do
    bindkey -M $m '^J' fzf-file-widget
  done
fi

# Disable pagers when the terminal is launched by Cline
if [[ -n "$CLINE_ACTIVE" ]]; then
  export PAGER=cat
  export GIT_PAGER=cat
  export SYSTEMD_PAGER=cat
  export LESS="-FRX"
fi
