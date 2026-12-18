-- Applies camera-setup.sh whenever the virtual camera starts.

local obs = obslua

-- After the capture sources have opened the camera and could no longer reset
-- its settings.
local DELAY_MS = 2000

local function quote(s)
  return "'" .. s:gsub("'", "'\\''") .. "'"
end

local function run_setup()
  obs.remove_current_callback()
  -- idle-fps.lua restarts the virtual camera right after its first start,
  -- and at its idle FPS timers fire too late to be re-armed by the restart.
  if not obs.obs_frontend_virtualcam_active() then
    return
  end
  obs.script_log(obs.LOG_INFO, "Applying camera settings")
  -- In the background: uvc-util calls would stall the graphics thread.
  os.execute("/bin/sh " .. quote(script_path() .. "camera-setup.sh")
    .. " >/dev/null 2>&1 &")
end

local function on_event(event)
  if event == obs.OBS_FRONTEND_EVENT_VIRTUALCAM_STARTED then
    obs.timer_remove(run_setup)
    obs.timer_add(run_setup, DELAY_MS)
  end
end

function script_description()
  return "Runs camera-setup.sh " .. DELAY_MS / 1000 .. " seconds after the "
    .. "virtual camera starts."
end

function script_load(_)
  obs.obs_frontend_add_event_callback(on_event)
end

function script_unload()
  obs.timer_remove(run_setup)
end
