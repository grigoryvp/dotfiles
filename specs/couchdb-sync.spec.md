# CouchDB Sync

Keeps every user database in sync between the laptops and desktops of one
tailnet user. A device starts syncing once configured and drops out while it
is offline; edits reach online devices in seconds.

## Components

- **Reconciler** (`couchdb-sync.sh`): one pass per run, brings the local
  `_replicator` to the wanted state.
- **macOS**: LaunchAgent `local.couchdb-sync` from `configure_macos.sh`,
  every 60 s and on a network change, log in
  `~/Library/Logs/couchdb-sync.log`.
- **Linux**: systemd user timer `couchdb-sync.timer` from
  `configure_linux.sh`, every 60 s, with linger for servers.
- **Windows**: scheduled task `couchdb-sync` from `configure_win.ps1`, every
  60 s, runs the script with the shell of Git for Windows, log in
  `~/AppData/Local/couchdb-sync.log`.

## Design

- **Pull only**: each device creates pulls from its peers into itself and
  touches no other device. A reinstalled or lost device needs no cleanup
  elsewhere, there is no shared list of devices.
- **Peers**: Tailscale is the registry. Online peers with the `UserID` of
  `Self`, so devices of another tailnet user never take part even without
  ACLs. A peer counts when `_up` answers without a password and
  `_all_dbs` answers with it: the password goes only to a CouchDB.
- **Addresses**: the tailnet IPv4, not the MagicDNS name: the Linux CouchDB
  runs in Docker, which does not resolve tailnet names.
- **Databases**: the union of `_all_dbs` of this device and the live peers,
  without system ones. A new database spreads by itself; a deleted one comes
  back from the peers.
- **Offline peers**: their documents are deleted, not left to the
  replicator's backoff of up to 8 hours, and created anew when the peer is
  back. Crashing and failed jobs are recreated for the same reason.
- **Ownership**: documents `pull-<db>-from-<host>` with
  `"managed_by": "couchdb-sync"`; other `_replicator` documents are left
  alone. A document whose source URL changed is recreated.
- **Failures**: without the local CouchDB or `tailscale status` the pass
  does nothing, so a transient failure does not drop all peers.
