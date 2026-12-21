#!/bin/sh
# Keeps STATE_FILE listing bundle ids of apps that use any camera, one per
# line, except OBS itself. There is no API to tell who uses a camera: macOS
# marks a camera as in use by any process, and the OBS virtual camera is
# always in use by OBS while it runs. Control Center logs per-app attribution
# for its menu bar indicator, and that log is the source here.
#
# The camera attribution may get lost when an app switches cameras during a
# call, so an app that used a camera is listed until it releases the
# microphone too.
#
# Usage: camera-users.sh OBS_PID STATE_FILE. Exits when OBS exits.

obs_pid=$1
state=$2
marker="Active activity attributions changed to"
predicate="subsystem == \"com.apple.controlcenter\""
predicate="$predicate AND category == \"sensor-indicators\""
predicate="$predicate AND eventMessage BEGINSWITH \"$marker\""
nl='
'
users=

# Reads log lines from stdin. With "live" argument updates the state file
# after each change.
track_users() {
  while IFS= read -r line; do
    case $line in
      # The log header quotes the predicate, marker included.
      *"$marker ["*) ;;
      *) continue ;;
    esac
    prev=$users
    users=
    old_ifs=$IFS
    IFS='"'
    for item in ${line#*"$marker"}; do
      app=${item#*:}
      case $item in
        *:com.obsproject.obs-studio) continue ;;
        cam:*) ;;
        mic:*)
          case $nl$prev in
            *"$nl$app$nl"*) ;;
            *) continue ;;
          esac ;;
        *) continue ;;
      esac
      case $nl$users in
        *"$nl$app$nl"*) ;;
        *) users=$users$app$nl ;;
      esac
    done
    IFS=$old_ifs
    [ "$1" != live ] || write_users
  done
}

write_users() {
  printf '%s' "$users" > "$state.tmp"
  mv -f "$state.tmp" "$state"
}

fifo="$state.fifo"
rm -f "$fifo"
mkfifo "$fifo" || exit 1

# Started before reading the history, so no change in between is lost. The
# stream can't open the fifo until a reader does.
/usr/bin/log stream --style compact --predicate "$predicate" > "$fifo" &
log_pid=$!
exec 3< "$fifo"

# Outlives an OBS crash otherwise.
(
  while kill -0 "$obs_pid" 2>/dev/null; do
    sleep 5
  done
  kill "$log_pid" 2>/dev/null
) &
watch_pid=$!

trap 'kill "$log_pid" "$watch_pid" 2>/dev/null; rm -f "$fifo"' EXIT
trap 'exit' HUP INT TERM

# Only changes are logged, so the current state is rebuilt from the history.
# Not a pipe: it would set $users in a subshell.
track_users <<EOF
$(/usr/bin/log show --style compact --last 1d --predicate "$predicate")
EOF
write_users

track_users live <&3
