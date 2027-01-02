# Periodic tasks

Runs Python tasks of this project and of the private `~/tools` every hour, on
all computers or only on the leader of the etcd cluster.

## Design

- **One entry in the system scheduler** per computer: LaunchAgent
  `local.periodic`, systemd user timer `periodic.timer`, scheduled task
  `periodic`. It starts `periodic.sh` or `periodic.ps1`, which run the
  dispatcher `periodic`. So a new task needs only `git pull`, not another run
  of the `configure_*` scripts.
- **Declaration**: `<package>/catalog-info.yaml` with the command in
  `metadata.name` and `all` or `leader` in `metadata.periodic`. Without that
  field it is not a periodic task.
- **Isolation**: tasks run one by one, each with `uv run` of its project and 10
  minutes at most. A failed one does not stop the others, but the exit code of
  the whole run is 1.
- **Own environment** `.venv-periodic`: on Windows the running `screen-mcp`
  locks the files of `.venv`, so uv could not update it.
- **Log**: the outcome of each task, `periodic.log` in `~/Library/Logs` or
  `~/AppData/Local`, `journalctl --user -u periodic` on Linux.

## Leader

- The leader is the raft leader with non-empty `IS_ETCD_LEADER` in `~/.env`.
  Etcd may elect another computer, for a minute or until an allowed one is
  online. Leader tasks run nowhere then.
- `/health` of the local etcd goes before the leader flag in `/metrics`: it
  needs a quorum, so a former leader that wakes up does not answer yes. Neither
  needs the password.
- Without an answer for a minute the leader is unknown, and its tasks are
  skipped until the next hour. This includes one computer of three being
  online.
- Checked only before a task starts, there is no lock. After a change of the
  leader a task may run twice in an hour or overlap with itself.

## Tasks

- `heartbeat`, on all: writes `host:<CouchDB server uuid>` to the CouchDB
  database `heartbeat` with `host` (the tailnet name, as in etcd), `leader`
  (`null` if unknown or on an etcd error) and `seen_at`. Only the last state is kept. A sleeping
  former leader keeps `leader: true`, so look at `seen_at` too.
- `report`, on the leader: does nothing yet.
