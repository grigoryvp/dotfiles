-- OBS writes some edits, like moving a source in the preview or hiding it, to
-- disk only on exit or together with another edit. Lets "obs save" get them
-- from a running OBS, see template.py.

local obs = obslua

local POLL_MS = 500

local request_file = os.getenv("HOME") .. "/Library/Application Support/"
  .. "obs-studio/basic/scenes/main.json.save-request"

local function poll()
  if os.remove(request_file) then
    obs.obs_frontend_save()
  end
end

function script_description()
  return "Saves the scene collection when \"obs save\" asks for it."
end

function script_load(_)
  obs.timer_add(poll, POLL_MS)
end

function script_unload()
  obs.timer_remove(poll)
end
