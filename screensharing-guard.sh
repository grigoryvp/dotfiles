#!/bin/sh
# Lets Screen Sharing in only via the Tailscale utun. Run as root by launchd
# at boot, on each network change and periodically: the utun number differs
# between Tailscale starts, and other software may disable pf.

# The stock /etc/pf.conf, restored by macOS updates, evaluates all children
# of "com.apple". Sorts before Apple's own numbered anchors.
anchor="com.apple/000.screensharing-guard"
# pf drops its enable references on reboot, same as /var/run
token_file=/var/run/screensharing-guard.pftoken

# Other VPNs (NetBird, some corporate ones) also use the 100.64.0.0/10 range
# on utun, while this ULA prefix is Tailscale's own. A tailnet with IPv6
# disabled leaves Screen Sharing blocked.
tsif=$(ifconfig | awk '
  /^[^ \t]/ { name = substr($1, 1, length($1) - 1) }
  name ~ /^utun/ && $1 == "inet6" && tolower($2) ~ /^fd7a:115c:a1e0:/ {
    print name; exit
  }')

rules=$(
  if [ -n "$tsif" ]; then
    echo "pass in quick on $tsif proto { tcp udp } to any port 5900"
  fi
  echo "block in quick proto { tcp udp } to any port 5900"
)

# Fails with "Resource busy" while another process changes pf, and launchd
# does not rerun a failed job until the next event
retry() {
  i=0
  until out=$("$@" 2>&1); do
    if [ $i -ge 50 ]; then
      echo "$out" >&2
      return 1
    fi
    sleep 0.2
    i=$((i+1))
  done
}

load_rules() {
  echo "$rules" | pfctl -a "$anchor" -f -
}

# Always warns that -f may flush the main ruleset, which it does not do for
# an anchor
retry load_rules || exit 1

# pf stays enabled while any reference is held, so other components that
# release theirs do not disable it. "pfctl -d" disables it regardless.
token=$(cat "$token_file" 2>/dev/null)
if [ -n "$token" ] \
  && pfctl -s References 2>/dev/null | grep -qw "$token" \
  && pfctl -s info 2>/dev/null | grep -q '^Status: Enabled'
then
  exit 0
fi
retry pfctl -E || exit 1
token=$(echo "$out" | awk '/^Token/ { print $3 }')
if [ -z "$token" ]; then
  echo "$out" >&2
  exit 1
fi
echo "$token" > "$token_file"
