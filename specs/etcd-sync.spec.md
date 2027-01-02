# etcd Sync

One etcd cluster of the laptops and desktops of one tailnet user. A device
joins it by itself once configured. Only for coordination, such as choosing
the device that runs a task (see
[periodic tasks](../tools/specs/periodic.md)): data is in CouchDB, so a lost
cluster is created anew.

## Components

- **Reconciler** (`etcd-sync.sh`): one pass per run, joins the cluster or
  takes the next step towards a voting member.
- **Creation** (`etcd-sync.sh create`): by hand, once for all devices.
- **macOS**: LaunchAgents `local.etcd` and `local.etcd-sync` (every 60 s)
  from `configure_macos.sh`, logs `etcd.log` and `etcd-sync.log` in
  `~/Library/Logs`.
- **Windows**: scheduled tasks `etcd` and `etcd-sync` (every 60 s) from
  `configure_win.ps1`, run with the shell of Git for Windows, logs `etcd.log`
  and `etcd-sync.log` in `~/AppData/Local`. The sync has no right to start
  other tasks: it only stops etcd, and the `etcd` task starts it again.
- Linux is not supported yet.

## Design

- **Creation is never automatic**: a device that sees no peers would create a
  second cluster with its own leader. It waits instead. `create` refuses if
  etcd answers on any online device. The configuration scripts
  end with `etcd-sync.sh check`, which shows the command if no cluster is
  found.
- **Peers**: the same as in [CouchDB Sync](couchdb-sync.spec.md), online
  tailnet devices with the `UserID` of `Self`.
- **Addresses**: etcd listens on localhost, Tailscale forwards the tailnet
  ports 2379 and 2380. Members are known by their tailnet IPv4.
- **Up to 5 members**: a quorum is counted from all members, including the
  offline ones. Other devices do not join.
- **Learners first**: a new member gets a vote only after it caught up.
- **Odd number of voters**: learners are promoted so that there are 1, 3 or
  5 voters. With two, either one going offline stops the cluster, and a
  reinstalled one could not be replaced. So the second device stays a learner
  until the third one joins.
- **Reinstalled device**: has no data but is in the list by name or address.
  Its old entry is removed and it joins again.
- **Removed device**: etcd does not start with the data of a removed member,
  so the data is moved to `etcd.removed` and the device joins again.
- **No quorum**: membership can't change, the reconciler waits. If the
  majority is lost for good, the cluster is created anew by hand.
- **Password**: user `root` with `ETCD_PASSWORD` from `~/.env`, the same on
  all devices, written there from the `etcd` entry of KeePassXC. `create`
  enables authentication, joining devices get it with the data. If that fails,
  the new cluster is dropped rather than left open.
- **Peer port**: 2380 does not check the password, only access rules of the
  tailnet or certificates can protect it.
- **Preferred leader**: `IS_ETCD_LEADER` in `~/.env`, read on every pass. The
  configuration scripts set it to 1; empty or missing means that the device
  should not lead. Raft has no priorities, so such a device, once
  elected, passes the leadership to an online one that may lead. If there is
  none, it stays the leader. Each device publishes its choice in etcd under
  `etcd-sync/leader/<name>`.

## Not implemented

- Removal of members that are offline for long.
