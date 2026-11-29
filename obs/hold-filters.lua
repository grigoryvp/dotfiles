-- Shows effect filters only while their hotkey is held. OBS is set to ignore
-- hotkeys while it is not focused, so plain keys work in OBS only.

local obs = obslua

-- "setting" is the key the binding is saved under in the scene collection
local FILTERS = {
  {
    name = "Glitch",
    hotkey = "glitch.hold",
    description = "Hold to glitch",
    setting = "glitch_hotkey",
    key = "OBS_KEY_J",
  },
  {
    name = "Matrix",
    hotkey = "matrix.hold",
    description = "Hold for Matrix orbit",
    setting = "matrix_hotkey",
    key = "OBS_KEY_K",
  },
}

local hotkey_ids = {}

local function set_filter(name, enabled)
  local sources = obs.obs_enum_sources()
  if sources == nil then
    return
  end
  for _, source in ipairs(sources) do
    local filter = obs.obs_source_get_filter_by_name(source, name)
    if filter ~= nil then
      obs.obs_source_set_enabled(filter, enabled)
      obs.obs_source_release(filter)
    end
  end
  obs.source_list_release(sources)
end

local function hide_all()
  for _, f in ipairs(FILTERS) do
    set_filter(f.name, false)
  end
end

-- A collection saved while a key was held keeps its filters enabled
local function on_event(event)
  if event == obs.OBS_FRONTEND_EVENT_FINISHED_LOADING
    or event == obs.OBS_FRONTEND_EVENT_SCENE_COLLECTION_CHANGED then
    hide_all()
  end
end

function script_description()
  return "Shows effect filters while their hotkeys are held."
end

function script_load(settings)
  for _, f in ipairs(FILTERS) do
    local id = obs.obs_hotkey_register_frontend(
      f.hotkey, f.description,
      function(pressed) set_filter(f.name, pressed) end)
    hotkey_ids[f.setting] = id
    local binding = obs.obs_data_get_array(settings, f.setting)
    -- Missing means never saved; an empty array is a binding cleared by hand
    if binding == nil then
      binding = obs.obs_data_array_create()
      local key = obs.obs_data_create()
      obs.obs_data_set_string(key, "key", f.key)
      obs.obs_data_array_push_back(binding, key)
      obs.obs_data_release(key)
    end
    obs.obs_hotkey_load(id, binding)
    obs.obs_data_array_release(binding)
  end
  obs.obs_frontend_add_event_callback(on_event)
  -- Covers a reload from the Scripts window, which fires no loading event
  hide_all()
end

function script_save(settings)
  for setting, id in pairs(hotkey_ids) do
    local binding = obs.obs_hotkey_save(id)
    obs.obs_data_set_array(settings, setting, binding)
    obs.obs_data_array_release(binding)
  end
end
