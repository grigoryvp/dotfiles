#!/bin/sh
# Joins this device to the etcd cluster of the online tailnet devices of the
# same user, see specs/etcd-sync.spec.md. One pass per run.
# "etcd-sync.sh create" creates the cluster, once for all devices.
# "etcd-sync.sh check" only tells how to do it if there is no cluster.
# "etcd-sync.sh run" runs etcd itself if this device is in a cluster, used
# on Windows, where the scheduled task "etcd" repeats it every minute.

set -u

CONF="$HOME/.config/etcd/etcd.yml"
DATA="$HOME/.local/share/etcd"
STATE="$HOME/.config/etcd/last-message"
LABEL=local.etcd
MAX_MEMBERS=5
# Under it each voting member stores its IS_ETCD_LEADER by its name
LEADER_KEY=etcd-sync/leader

# The shell of Git for Windows, which should not "fix" arguments with slashes
windows=
command -v cygpath >/dev/null && windows=1
export MSYS2_ARG_CONV_EXCL='*'

# Path for programs that are not a part of the shell
_native() {
  if [ -n "$windows" ]; then cygpath -m "$1"; else printf '%s\n' "$1"; fi
}

_log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*"
}

# For states that last: logs only when the message changes
_log_state() {
  [ "$*" = "$(cat "$STATE" 2>/dev/null)" ] && return 0
  mkdir -p "${STATE%/*}"
  echo "$*" > "$STATE"
  _log "$*"
}

_tailscale() {
  # The cask does not add the cli to PATH
  app=/Applications/Tailscale.app/Contents/MacOS/Tailscale
  if [ -x "$app" ]; then
    TAILSCALE_BE_CLI=1 "$app" "$@"
  else
    tailscale "$@"
  fi
}

# Usage: _ctl address args
# The password is in the environment to stay out of the process list. Etcd
# ignores it until authentication is enabled.
_ctl() {
  addr=$1
  shift
  ETCDCTL_USER="root:$pass" _etcdctl "$addr" "$@"
}

# Usage: _etcdctl address args
_etcdctl() {
  addr=$1
  shift
  etcdctl --endpoints="http://$addr:2379" --dial-timeout=2s \
    --command-timeout=5s "$@"
}

_is_etcd() {
  curl -sf -m 2 "http://$1:2379/version" 2>/dev/null | grep -q etcdserver
}

# Succeeds only if the password works and nothing is readable without it
_enable_auth() {
  printf '%s\n' "$pass" \
    | _etcdctl 127.0.0.1 user add root --interactive=false >/dev/null \
    && _etcdctl 127.0.0.1 auth enable >/dev/null \
    && _ctl 127.0.0.1 member list >/dev/null \
    && ! _etcdctl 127.0.0.1 get test >/dev/null 2>&1
}

# A cluster that failed to get a password must not stay open to the tailnet
_drop_cluster() {
  # Without the config the agent does not start etcd again
  rm -f "$CONF"
  _kill_etcd
  rm -rf "$DATA"
}

_kill_etcd() {
  if [ -n "$windows" ]; then
    taskkill /F /IM etcd.exe >/dev/null 2>&1
    # Its files are locked until it is gone
    sleep 2
  else
    launchctl kill SIGKILL "gui/$(id -u)/$LABEL"
  fi
}

_start_etcd() {
  if [ -n "$windows" ]; then
    # The scheduled task starts it again within a minute
    _kill_etcd
  else
    launchctl kickstart -k "gui/$(id -u)/$LABEL"
  fi
}

# Usage: _write_conf initial_cluster new|existing
_write_conf() {
  mkdir -p "${CONF%/*}"
  # Only listens on localhost, Tailscale itself forwards the tailnet ports.
  # Timeouts are above the defaults of 100 and 1000 ms because of Wi-Fi.
  cat > "$CONF" <<END
name: $self
data-dir: $(_native "$DATA")
listen-client-urls: http://127.0.0.1:2379
listen-peer-urls: http://127.0.0.1:2380
advertise-client-urls: http://$ip:2379
initial-advertise-peer-urls: http://$ip:2380
initial-cluster: $1
initial-cluster-state: $2
initial-cluster-token: home
heartbeat-interval: 300
election-timeout: 3000
max-learners: 2
log-level: warn
END
}

if [ "${1:-}" = run ]; then
  [ -e "$CONF" ] || exit 0
  etcd --config-file "$(_native "$CONF")"
  exit $?
fi

# IS_ETCD_LEADER from ~/.env, read in the same way by tools/common/env.py
_want_leader() {
  sed -n 's/^[[:space:]]*\(export \)\{0,1\}IS_ETCD_LEADER=//p' ~/.env \
    | tail -n 1 | sed 's/#.*//' | tr -d "\r\t\"' "
}

# Usage: _pass_leadership
# Keeps the leader on devices with non-empty IS_ETCD_LEADER in ~/.env. The
# choice of each device is in etcd itself: others can't read its ~/.env. Raft
# elects anyone, so an unwanted leader gives the leadership away.
_pass_leadership() {
  want=$(_want_leader)
  old=$(_ctl "$via" get "$LEADER_KEY/$self" --print-value-only 2>/dev/null) \
    || return 0
  if [ "$old" != "$want" ]; then
    _ctl "$via" put "$LEADER_KEY/$self" "$want" >/dev/null 2>&1 || return 0
    _log "IS_ETCD_LEADER is now '$want'"
  fi
  [ -n "$want" ] && return 0
  # The first boolean is "is leader", columns before it depend on the version
  leader=$(_ctl 127.0.0.1 endpoint status -w simple 2>/dev/null \
    | awk -F ', ' '{ for (i = 1; i <= NF; i++)
      if ($i == "true" || $i == "false") { print $i; exit } }')
  [ "$leader" = true ] || return 0
  grep ', started, .*, false$' "$tmp/members" | grep -v "^$my_id," \
    | cut -d, -f1,3,4 | tr -d ' ' > "$tmp/voters"
  while IFS=, read -r id name url; do
    host=${url#http://}
    host=${host%:2380}
    # Stdin is the list of voters
    may=$(_ctl "$via" get "$LEADER_KEY/$name" --print-value-only \
      2>/dev/null </dev/null)
    [ -n "$may" ] && _is_etcd "$host" || continue
    # Refused if the other device does not catch up in time
    if _ctl 127.0.0.1 move-leader "$id" >/dev/null 2>&1 </dev/null; then
      _log "passed the leadership to $name"
      return 0
    fi
    _log "❌ failed to pass the leadership to $name"
  done < "$tmp/voters"
}

command -v etcdctl >/dev/null || { echo "❌ No etcdctl" >&2; exit 1; }
# A file edited by hand on Windows may have CRLF
pass=$(sed -n 's/^export ETCD_PASSWORD=//p' ~/.env 2>/dev/null | tr -d '\r')
if [ -z "$pass" ]; then
  echo "❌ No ETCD_PASSWORD in ~/.env" >&2
  exit 1
fi
if ! status=$(_tailscale status --json 2>/dev/null) \
  || [ "$(printf '%s' "$status" | yq -p json -oy '.BackendState')" \
    != Running ]
then
  [ "${1:-}" = create ] || exit 0
  echo "❌ Tailscale is not connected" >&2
  exit 1
fi

tmp=$(umask 077 && mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT

printf '%s' "$status" | yq -p json -oy '
  (.Self.DNSName | split(".") | .[0]) + " "
  + (.Self.TailscaleIPs[] | select(test("^[0-9.]+$")))
' > "$tmp/self"
read -r self ip < "$tmp/self"
if [ -z "${self:-}" ] || [ -z "${ip:-}" ]; then
  echo "❌ No name or address of this device in Tailscale" >&2
  exit 1
fi
my_url="http://$ip:2380"

# Devices of other tailnet users never take part
printf '%s' "$status" | yq -p json -oy '
  .Self.UserID as $u | (.Peer // {}) | .[]
  | select(.Online and .UserID == $u)
  | .TailscaleIPs[] | select(test("^[0-9.]+$"))
' > "$tmp/peers"

# $seen: some etcd answers. $via: one that answers for the whole cluster,
# which needs a quorum and a voting member.
seen=
via=
denied=
for addr in 127.0.0.1 $(cat "$tmp/peers"); do
  _is_etcd "$addr" || continue
  seen=$addr
  # id, started|unstarted, name, peer url, client url, is learner
  if _ctl "$addr" member list -w simple > "$tmp/members" 2> "$tmp/err"; then
    via=$addr
    break
  fi
  grep -q 'authentication failed' "$tmp/err" && denied=$addr
done

if [ "${1:-}" = create ]; then
  if [ -n "$seen" ]; then
    echo "❌ There is already etcd on $seen, not creating a cluster" >&2
    exit 1
  fi
  if [ -d "$DATA/member" ]; then
    echo "❌ This device was in a cluster, its data is in '$DATA'" >&2
    exit 1
  fi
  _write_conf "$self=$my_url" new
  if ! _start_etcd; then
    rm -f "$CONF"
    echo "❌ Failed to start etcd, is it set up on this device?" >&2
    exit 1
  fi
  i=0
  until _etcdctl 127.0.0.1 endpoint health >/dev/null 2>&1; do
    if [ $i -ge 90 ]; then
      _drop_cluster
      echo "❌ etcd did not start, see its log" >&2
      exit 1
    fi
    sleep 1
    i=$((i+1))
  done
  if ! _enable_auth; then
    _drop_cluster
    echo "❌ Failed to set the password, the cluster is not created" >&2
    exit 1
  fi
  _log_state "created the cluster on $self"
  exit 0
elif [ "${1:-}" = check ]; then
  if [ -z "$seen" ] && ! [ -d "$DATA/member" ]; then
    echo "⚠️ No etcd cluster found on online devices. If this is the first" \
      "device, create it${windows:+ in Git Bash}:"
    echo "  sh ~/dotfiles/etcd-sync.sh create"
  fi
  exit 0
elif [ $# -gt 0 ]; then
  echo "Usage: etcd-sync.sh [create|check|run]" >&2
  exit 1
fi

if [ -z "$via" ]; then
  if [ -n "$denied" ]; then
    _log_state "❌ etcd on $denied rejects the password from ~/.env"
  elif [ -n "$seen" ]; then
    _log_state "waiting: the cluster has no quorum"
  elif [ -d "$DATA/member" ]; then
    _log_state "waiting: etcd does not answer here or on online devices"
  else
    _log_state "waiting: no cluster found, 'etcd-sync.sh create' creates one"
  fi
  exit 0
fi

# An unstarted member has no name yet, a reinstalled device may have a new
# address
mine=$(awk -F ', ' -v n="$self" -v u="$my_url" \
  '$3 == n || $4 == u { print; exit }' "$tmp/members")
my_id=${mine%%,*}

if [ -d "$DATA/member" ] && [ -z "$mine" ]; then
  # etcd never starts again with the data of a removed member
  rm -rf "$DATA.removed"
  mv "$DATA" "$DATA.removed" || exit 1
  rm -f "$CONF"
  _log "removed from the cluster, joining again"
fi

if ! [ -d "$DATA/member" ]; then
  case "$mine" in
    *", unstarted, "*)
      # Added by a previous pass, but etcd did not start
      if [ -e "$CONF" ] && grep -qF "=$my_url" "$CONF"; then
        _start_etcd
        _log_state "waiting: added to the cluster, starting etcd"
        exit 0
      fi
      ;;
  esac
  if [ -n "$mine" ]; then
    if ! _ctl "$via" member remove "$my_id" >/dev/null 2> "$tmp/err"; then
      _log_state "❌ failed to remove the old $self: $(tail -n 1 "$tmp/err")"
      exit 1
    fi
    _log "removed the old $self from the cluster"
    grep -v "^$my_id," "$tmp/members" > "$tmp/rest"
    mv "$tmp/rest" "$tmp/members"
  fi
  # Its name is not known yet, and the list below needs all names
  if grep -q ', unstarted, ' "$tmp/members"; then
    _log_state "waiting: another device is joining"
    exit 0
  fi
  if [ "$(grep -c . "$tmp/members")" -ge $MAX_MEMBERS ]; then
    _log_state "not joining: the cluster already has $MAX_MEMBERS members"
    exit 0
  fi
  if ! _ctl "$via" member add "$self" --learner --peer-urls="$my_url" \
    > "$tmp/added" 2> "$tmp/err"
  then
    _log_state "❌ failed to join: $(tail -n 1 "$tmp/err")"
    exit 1
  fi
  cluster=$(sed -n 's/^ETCD_INITIAL_CLUSTER="\(.*\)"$/\1/p' "$tmp/added")
  _write_conf "$cluster" existing
  _start_etcd
  _log_state "joined the cluster as a learner"
  exit 0
fi

case "$mine" in
  *", $my_url, "*) ;;
  *)
    _log_state "❌ the address of $self changed to $ip, the cluster has: $mine"
    exit 1
    ;;
esac
case "$mine" in
  *", true") ;;
  *)
    _log_state "voting member of the cluster"
    _pass_leadership
    exit 0
    ;;
esac

# The number of voters is kept odd: with two of them any one going offline
# stops the cluster, and a reinstalled one could never be replaced
voters=$(grep -c ', false$' "$tmp/members")
need=$((2 - (voters + 1) % 2))
: > "$tmp/ready"
grep ', true$' "$tmp/members" | grep ', started, ' | cut -d, -f1,5 \
  | tr -d ' ' | while IFS=, read -r id url; do
  addr=${url#http://}
  addr=${addr%:2379}
  # Etcd is not reachable via the tailnet address of this device itself
  [ "$id" = "$my_id" ] && addr=127.0.0.1
  # Not etcdctl: a learner does not accept logins
  _is_etcd "$addr" && echo "$id" >> "$tmp/ready"
done
if [ "$(grep -c . "$tmp/ready")" -lt $need ]; then
  _log_state "learner: waiting for one more device to get an odd number of" \
    "voters"
  exit 0
fi
# One device promotes both
[ "$(head -n 1 "$tmp/ready")" = "$my_id" ] || exit 0
for id in $(head -n $need "$tmp/ready"); do
  # Refused until the learner catches up with the leader
  if _ctl "$via" member promote "$id" >/dev/null 2> "$tmp/err"; then
    _log "promoted $id to a voting member"
  else
    _log_state "waiting: $id is not promoted: $(tail -n 1 "$tmp/err")"
  fi
done
