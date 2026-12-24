#!/bin/sh
# Pulls every user database from the CouchDB of every online tailnet device
# of the same user, see specs/couchdb-sync.spec.md. One pass per run.

set -u

LOCAL=http://127.0.0.1:5984
MARK=couchdb-sync

pass=$(sed -n 's/^export COUCHDB_PASSWORD=//p' ~/.env 2>/dev/null)
if [ -z "$pass" ]; then
  echo "❌ No COUCHDB_PASSWORD in ~/.env" >&2
  exit 1
fi

# The password goes via stdin to stay out of the process list
_curl() {
  printf 'user = "admin:%s"\n' "$pass" | curl -sf -m "${TIMEOUT:-5}" -K - "$@"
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

# Characters allowed in database names that need escaping in a URL path
_enc() {
  printf '%s' "$1" \
    | sed -e 's|/|%2F|g' -e 's|+|%2B|g' -e 's|\$|%24|g' \
      -e 's|(|%28|g' -e 's|)|%29|g'
}

_log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*"
}

# Not up yet after boot or a restart: the next run retries
_curl "$LOCAL/_up" >/dev/null || exit 0
# A transient failure must not look like all peers going offline
status=$(_tailscale status --json 2>/dev/null) || exit 0

tmp=$(umask 077 && mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT

# Devices of other tailnet users never take part
printf '%s' "$status" | yq -p json -oy '
  .Self.UserID as $u | (.Peer // {}) | .[]
  | select(.Online and .UserID == $u)
  | (.DNSName | split(".") | .[0]) + " "
    + (.TailscaleIPs[] | select(test("^[0-9.]+$")))
' > "$tmp/peers"

# Without pipefail a curl failure in a pipe would read as an empty answer
out=$(_curl "$LOCAL/_all_dbs") || exit 1
printf '%s' "$out" | yq -p json -oy '.[]' > "$tmp/dbs"
: > "$tmp/live"
while read -r host ip; do
  # Unauthenticated first: the password goes only to a CouchDB
  curl -sf -m 1 -o /dev/null "http://$ip:5984/_up" || continue
  # Also fails on another password, which replication would fail on too
  if out=$(TIMEOUT=2 _curl "http://$ip:5984/_all_dbs"); then
    echo "$host $ip" >> "$tmp/live"
    printf '%s' "$out" | yq -p json -oy '.[]' >> "$tmp/dbs"
  fi
done < "$tmp/peers"

grep -v '^_' "$tmp/dbs" | sort -u | while read -r db; do
  while read -r host ip; do
    echo "pull-$db-from-$host http://$ip:5984/$(_enc "$db")"
  done < "$tmp/live"
done > "$tmp/want"

out=$(_curl "$LOCAL/_replicator/_all_docs?include_docs=true") || exit 1
printf '%s' "$out" | yq -p json -oy "
  .rows[].doc | select(.managed_by == \"$MARK\")
  | ._id + \" \" + ._rev + \" \" + .source.url
" > "$tmp/have"
# Restarted at once instead of waiting out the backoff of up to 8 hours
out=$(_curl "$LOCAL/_scheduler/docs/_replicator") || exit 1
printf '%s' "$out" | yq -p json -oy '
  .docs[] | select(.state == "crashing" or .state == "error"
    or .state == "failed") | .doc_id
' > "$tmp/broken"

: > "$tmp/kept"
while read -r id rev url; do
  if grep -qxF "$id $url" "$tmp/want" && ! grep -qxF "$id" "$tmp/broken"
  then
    echo "$id $url" >> "$tmp/kept"
  elif _curl -o /dev/null -X DELETE \
    "$LOCAL/_replicator/$(_enc "$id")?rev=$rev"
  then
    _log "removed $id"
  else
    _log "❌ failed to remove $id" >&2
  fi
done < "$tmp/have"

auth="{\"basic\":{\"username\":\"admin\",\"password\":\"$pass\"}}"
while read -r id url; do
  grep -qxF "$id $url" "$tmp/kept" && continue
  db=${id#pull-}
  db=${db%-from-*}
  printf '{"source":{"url":"%s","auth":%s},
    "target":{"url":"%s/%s","auth":%s},
    "continuous":true,"create_target":true,"managed_by":"%s"}' \
    "$url" "$auth" "$LOCAL" "$(_enc "$db")" "$auth" "$MARK" > "$tmp/body"
  if _curl -o /dev/null -X PUT -H 'Content-Type: application/json' \
    --data-binary @"$tmp/body" "$LOCAL/_replicator/$(_enc "$id")"
  then
    _log "created $id"
  else
    _log "❌ failed to create $id" >&2
  fi
done < "$tmp/want"
