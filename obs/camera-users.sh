#!/bin/sh
# Keeps STATE_FILE listing bundle ids of apps that use any camera, one per
# line, except OBS itself. There is no API to tell who uses a camera: macOS
# marks a camera as in use by any process, and the OBS virtual camera is
# always in use by OBS while it runs. Control Center logs per-app attribution
# for its menu bar indicator, and that log is the source here.
#
# The camera attribution may get lost when an app switches cameras during a
# call, so an app that used a camera is listed until it releases the
# microphone too. An app restarting its media may also release both for a few
# seconds and get the microphone back without the camera.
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
# Matches STOP_DELAY_NS in auto-vcam.lua.
grace=15
users=
# "app seconds" lines: when an app was last listed.
recent=

# Reads log lines from stdin. With "live" argument updates the state file
# after each change.
track_users() {
  while IFS= read -r line; do
    case $line in
      # The log header quotes the predicate, marker included.
      *"$marker ["*) ;;
      *) continue ;;
    esac
    # Event time, without milliseconds.
    now=$(date -j -f '%Y-%m-%d %H:%M:%S' "${line%%.*}" +%s) || continue
    old_ifs=$IFS
    IFS=$nl
    kept=
    for entry in $recent; do
      [ $((now - ${entry##* })) -gt $grace ] || kept=$kept$entry$nl
    done
    # Listed apps stay listed until this event.
    for app in $users; do
      kept="$kept$app $now$nl"
    done
    recent=$kept
    users=
    IFS='"'
    for item in ${line#*"$marker"}; do
      app=${item#*:}
      case $item in
        *:com.obsproject.obs-studio) continue ;;
        cam:*) ;;
        mic:*)
          case $nl$recent in
            *"$nl$app "*) ;;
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
