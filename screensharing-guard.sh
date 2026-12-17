#!/bin/sh
# Lets Screen Sharing in only via the Tailscale utun. Run as root by launchd
# at boot and on each network change: the utun number differs between
# Tailscale starts.

# The stock /etc/pf.conf, restored by macOS updates, evaluates all children
# of "com.apple". Sorts before Apple's own numbered anchors.
anchor="com.apple/000.screensharing-guard"
# pf drops its enable references on reboot, same as /var/run
token_file=/var/run/screensharing-guard.pftoken

# Tailscale takes addresses from the 100.64.0.0/10 CGNAT range
tsif=$(ifconfig | awk '
  /^[^ \t]/ { name = substr($1, 1, length($1) - 1) }
  name ~ /^utun/ && $1 == "inet" {
    split($2, ip, ".")
    if (ip[1] == 100 && ip[2] >= 64 && ip[2] < 128) { print name; exit }
  }')

rules=$(
  if [ -n "$tsif" ]; then
    echo "pass in quick on $tsif proto { tcp udp } to any port 5900"
  fi
  echo "block in quick proto { tcp udp } to any port 5900"
)
# Always warns that -f may flush the main ruleset, which it does not do for
# an anchor
if ! out=$(echo "$rules" | pfctl -a "$anchor" -f - 2>&1); then
  echo "$out" >&2
  exit 1
fi

# pf stays enabled while any reference is held, so other components that
# release theirs do not disable it
token=$(cat "$token_file" 2>/dev/null)
if [ -z "$token" ] || ! pfctl -s References 2>/dev/null | grep -qw "$token"
then
  pfctl -E 2>&1 | awk '/^Token/ { print $3 }' > "$token_file"
fi
