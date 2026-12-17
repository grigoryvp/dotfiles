-- Runs the virtual camera only while some app uses a camera: apps see the
-- OBS virtual camera even while it is off, showing a placeholder, so
-- nothing reminds to turn it off after a call.

local obs = obslua

local POLL_MS = 1000
-- Apps reopen the camera when switching between cameras, and a call can be
-- rejoined.
local STOP_DELAY_NS = 15 * 1000000000

local state_file = (os.getenv("TMPDIR") or "/tmp/") .. "obs-camera-users"
local pid_file = state_file .. ".pid"

-- nil until the first state is known: the first one is acted upon, then
-- only changes, so a manual start or stop holds until the next change.
local last_users = nil
local idle_since = nil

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

  if users ~= last_users then
    last_users = users
    if users ~= "" then
      idle_since = nil
      if not obs.obs_frontend_virtualcam_active() then
        obs.script_log(obs.LOG_INFO, "Camera used by " .. users
          .. ", starting virtual camera")
        obs.obs_frontend_start_virtualcam()
      end
    else
      idle_since = obs.os_gettime_ns()
    end
  end

  if idle_since and obs.os_gettime_ns() - idle_since >= STOP_DELAY_NS then
    idle_since = nil
    if obs.obs_frontend_virtualcam_active() then
      obs.script_log(obs.LOG_INFO, "No camera users, stopping virtual camera")
      obs.obs_frontend_stop_virtualcam()
    end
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
    .. "last one stops."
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
