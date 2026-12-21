-- Runs the virtual camera only while some app uses a camera: apps see the
-- OBS virtual camera even while it is off, showing a placeholder, so
-- nothing reminds to turn it off after a call. See camera-users.sh for what
-- counts as using a camera.

local obs = obslua

local POLL_MS = 1000
-- Apps reopen the camera when switching between cameras, and a call can be
-- rejoined.
local STOP_DELAY_NS = 15 * 1000000000
local RESTART_GRACE_NS = 5 * 1000000000

local state_file = (os.getenv("TMPDIR") or "/tmp/") .. "obs-camera-users"
local pid_file = state_file .. ".pid"

local idle_since = nil
local started_at = nil

local function quote(s)
  return "'" .. s:gsub("'", "'\\''") .. "'"
end

local function read_users()
  local f = io.open(state_file, "r")
  if not f then
    return nil
  end
  local users = {}
  for line in f:lines() do
    if line ~= "" then
      table.insert(users, line)
    end
  end
  f:close()
  return table.concat(users, ", ")
end

local function poll()
  local users = read_users()
  if users == nil then
    return
  end

  local now = obs.os_gettime_ns()
  local active = obs.obs_frontend_virtualcam_active()
  if users ~= "" then
    idle_since = nil
    -- idle-fps.lua stops and restarts the virtual camera right after its
    -- start: starting it in between would make that restart fail.
    if not active
      and (not started_at or now - started_at >= RESTART_GRACE_NS)
    then
      started_at = now
      obs.script_log(obs.LOG_INFO, "Camera used by " .. users
        .. ", starting virtual camera")
      obs.obs_frontend_start_virtualcam()
    end
  elseif not active then
    idle_since = nil
  elseif not idle_since then
    idle_since = now
  elseif now - idle_since >= STOP_DELAY_NS then
    idle_since = nil
    obs.script_log(obs.LOG_INFO, "No camera users, stopping virtual camera")
    obs.obs_frontend_stop_virtualcam()
  end
end

local function stop_watcher()
  -- The pid file may be left by a crash, and its pid reused since.
  os.execute("pid=$(cat " .. quote(pid_file) .. " 2>/dev/null)"
    .. " && ps -p \"$pid\" -o command= | grep -q camera-users.sh"
    .. " && kill \"$pid\"")
  os.remove(pid_file)
  os.remove(state_file)
end

function script_description()
  return "Starts the virtual camera while any other app uses a camera and "
    .. "stops it " .. STOP_DELAY_NS / 1000000000 .. " seconds after the "
    .. "last one releases both the camera and the microphone."
end

function script_load(_)
  stop_watcher()
  -- $PPID of the shell running the command is OBS.
  os.execute("/bin/sh " .. quote(script_path() .. "camera-users.sh")
    .. " $PPID " .. quote(state_file)
    .. " >/dev/null 2>&1 & echo $! > " .. quote(pid_file))
  obs.timer_add(poll, POLL_MS)
end

function script_unload()
  obs.timer_remove(poll)
  stop_watcher()
end
