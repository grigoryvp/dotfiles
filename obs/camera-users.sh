#!/bin/sh
# Keeps STATE_FILE listing bundle ids of apps that use any camera, one per
# line, except OBS itself. There is no API to tell who uses a camera: macOS
# marks a camera as in use by any process, and the OBS virtual camera is
# always in use by OBS while it runs. Control Center logs per-app attribution
# for its menu bar indicator, and that log is the source here.
#
# Usage: camera-users.sh OBS_PID STATE_FILE. Exits when OBS exits.

obs_pid=$1
state=$2
marker="Active activity attributions changed to"
predicate="subsystem == \"com.apple.controlcenter\""
predicate="$predicate AND category == \"sensor-indicators\""
predicate="$predicate AND eventMessage BEGINSWITH \"$marker\""

write_users() {
  grep -o '"cam:[^"]*"' \
    | sed -e 's/^"cam://' -e 's/"$//' \
    | grep -vx com.obsproject.obs-studio > "$state.tmp"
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

# Only changes are logged: the last one in the history is the current state.
/usr/bin/log show --style compact --last 1d --predicate "$predicate" \
  | tail -n 1 \
  | write_users

while IFS= read -r line; do
  case $line in
    # The stream header quotes the predicate, marker included.
    *"$marker ["*) printf '%s\n' "$line" | write_users ;;
  esac
done <&3
