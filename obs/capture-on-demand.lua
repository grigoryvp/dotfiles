-- macOS shows the screen recording indicator while any ScreenCaptureKit
-- source runs, and these sources capture from creation to destruction, even
-- hidden or in an inactive scene. Keep screens captured only while the
-- virtual camera runs and system audio only while recording.
--
-- A screen capture source with no display stays idle, as with a
-- disconnected one, so its display is parked in its own settings. System
-- audio capture starts with any settings, so its sources are removed and
-- recreated; removed ones are kept in this script's settings, which are saved
-- with the scene collection.

local obs = obslua

local SCREEN_ID = "screen_capture"
local AUDIO_ID = "sck_audio_capture"
-- Other capture types don't select a display by UUID.
local SCREEN_TYPE_DISPLAY = 0
local PARKED_DISPLAY_KEY = "capture_on_demand_display_uuid"
local PARKED_AUDIO_KEY = "parked_audio"
-- Global audio devices are owned by the frontend, which recreates them from
-- the profile.
local FIRST_GLOBAL_AUDIO_CHANNEL = 1
local LAST_GLOBAL_AUDIO_CHANNEL = 6

local script_settings = nil
-- During exit or a scene collection switch sources are about to go away and
-- the collection is already saved.
local tearing_down = false

local function for_each_source(id, fn)
  local sources = obs.obs_enum_sources()
  for _, source in ipairs(sources) do
    -- A removed source lives on until its last reference is released.
    if obs.obs_source_get_unversioned_id(source) == id
      and not obs.obs_source_removed(source)
    then
      fn(source)
    end
  end
  obs.source_list_release(sources)
end

local function set_display(source, uuid)
  local update = obs.obs_data_create()
  obs.obs_data_set_string(update, "display_uuid", uuid)
  obs.obs_source_update(source, update)
  obs.obs_data_release(update)
end

local function park_screen(source)
  local settings = obs.obs_source_get_settings(source)
  local display = obs.obs_data_get_string(settings, "display_uuid")
  -- A display picked in properties while parked replaces the parked one.
  if obs.obs_data_get_int(settings, "type") == SCREEN_TYPE_DISPLAY
    and display ~= ""
  then
    obs.obs_data_set_string(settings, PARKED_DISPLAY_KEY, display)
    set_display(source, "")
  end
  obs.obs_data_release(settings)
end

local function unpark_screen(source)
  local settings = obs.obs_source_get_settings(source)
  local parked = obs.obs_data_get_string(settings, PARKED_DISPLAY_KEY)
  if parked ~= "" then
    -- Not erased: git reports a file as modified by its size alone, even if
    -- the clean filter drops the difference.
    obs.obs_data_set_string(settings, PARKED_DISPLAY_KEY, "")
    if obs.obs_data_get_string(settings, "display_uuid") == "" then
      set_display(source, parked)
    end
  end
  obs.obs_data_release(settings)
end

local function global_audio_uuids()
  local uuids = {}
  for channel = FIRST_GLOBAL_AUDIO_CHANNEL, LAST_GLOBAL_AUDIO_CHANNEL do
    local source = obs.obs_get_output_source(channel)
    if source then
      uuids[obs.obs_source_get_uuid(source)] = true
      obs.obs_source_release(source)
    end
  end
  return uuids
end

local function take_scene_items(source)
  local uuid = obs.obs_source_get_uuid(source)
  local saved = obs.obs_data_array_create()
  local scenes = obs.obs_frontend_get_scenes()
  for _, scene_source in ipairs(scenes) do
    local items = obs.obs_scene_enum_items(
      obs.obs_scene_from_source(scene_source))
    for _, item in ipairs(items) do
      if obs.obs_source_get_uuid(obs.obs_sceneitem_get_source(item)) == uuid
      then
        local data = obs.obs_data_create()
        obs.obs_data_set_string(data, "scene",
          obs.obs_source_get_uuid(scene_source))
        obs.obs_data_set_int(data, "id", obs.obs_sceneitem_get_id(item))
        obs.obs_data_set_int(data, "order",
          obs.obs_sceneitem_get_order_position(item))
        obs.obs_data_set_bool(data, "visible", obs.obs_sceneitem_visible(item))
        obs.obs_data_set_bool(data, "locked", obs.obs_sceneitem_locked(item))
        obs.obs_data_array_push_back(saved, data)
        obs.obs_data_release(data)
        obs.obs_sceneitem_remove(item)
      end
    end
    obs.sceneitem_list_release(items)
  end
  obs.source_list_release(scenes)
  return saved
end

local function park_audio_source(source)
  local entry = obs.obs_data_create()
  local data = obs.obs_save_source(source)
  obs.obs_data_set_obj(entry, "source", data)
  obs.obs_data_release(data)
  local items = take_scene_items(source)
  obs.obs_data_set_array(entry, "items", items)
  obs.obs_data_array_release(items)

  local parked = obs.obs_data_get_array(script_settings, PARKED_AUDIO_KEY)
    or obs.obs_data_array_create()
  obs.obs_data_array_push_back(parked, entry)
  obs.obs_data_set_array(script_settings, PARKED_AUDIO_KEY, parked)
  obs.obs_data_array_release(parked)
  obs.obs_data_release(entry)

  obs.script_log(obs.LOG_INFO, "Removing \""
    .. obs.obs_source_get_name(source) .. "\" until recording starts")
  obs.obs_source_remove(source)
end

local function park_audio()
  local global = global_audio_uuids()
  for_each_source(AUDIO_ID, function(source)
    if not global[obs.obs_source_get_uuid(source)] then
      park_audio_source(source)
    end
  end)
end

local function restore_scene_item(source, data)
  local scene_source = obs.obs_get_source_by_uuid(
    obs.obs_data_get_string(data, "scene"))
  if not scene_source then
    return
  end
  local scene = obs.obs_scene_from_source(scene_source)
  if scene then
    local item = obs.obs_scene_add(scene, source)
    obs.obs_sceneitem_set_id(item, obs.obs_data_get_int(data, "id"))
    obs.obs_sceneitem_set_order_position(item,
      obs.obs_data_get_int(data, "order"))
    obs.obs_sceneitem_set_visible(item, obs.obs_data_get_bool(data, "visible"))
    obs.obs_sceneitem_set_locked(item, obs.obs_data_get_bool(data, "locked"))
  end
  obs.obs_source_release(scene_source)
end

local function unpark_audio_source(entry)
  local data = obs.obs_data_get_obj(entry, "source")
  local source = obs.obs_load_source(data)
  obs.obs_data_release(data)
  if not source then
    return
  end

  obs.script_log(obs.LOG_INFO, "Restoring \""
    .. obs.obs_source_get_name(source) .. "\"")
  obs.obs_source_load2(source)
  local items = obs.obs_data_get_array(entry, "items")
  for i = 0, obs.obs_data_array_count(items) - 1 do
    local item = obs.obs_data_array_item(items, i)
    restore_scene_item(source, item)
    obs.obs_data_release(item)
  end
  obs.obs_data_array_release(items)
  obs.obs_source_release(source)
end

local function unpark_audio()
  local parked = obs.obs_data_get_array(script_settings, PARKED_AUDIO_KEY)
  if not parked then
    return
  end
  for i = 0, obs.obs_data_array_count(parked) - 1 do
    local entry = obs.obs_data_array_item(parked, i)
    unpark_audio_source(entry)
    obs.obs_data_release(entry)
  end
  obs.obs_data_array_release(parked)
  obs.obs_data_erase(script_settings, PARKED_AUDIO_KEY)
end

local function apply()
  if obs.obs_frontend_virtualcam_active() then
    for_each_source(SCREEN_ID, unpark_screen)
  else
    for_each_source(SCREEN_ID, park_screen)
  end
  if obs.obs_frontend_recording_active() then
    unpark_audio()
  else
    park_audio()
  end
end

local function on_event(event)
  if event == obs.OBS_FRONTEND_EVENT_VIRTUALCAM_STARTED then
    for_each_source(SCREEN_ID, unpark_screen)
  elseif event == obs.OBS_FRONTEND_EVENT_VIRTUALCAM_STOPPED then
    for_each_source(SCREEN_ID, park_screen)
  elseif event == obs.OBS_FRONTEND_EVENT_RECORDING_STARTING then
    unpark_audio()
  elseif event == obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED then
    park_audio()
  elseif event == obs.OBS_FRONTEND_EVENT_FINISHED_LOADING
    or event == obs.OBS_FRONTEND_EVENT_SCENE_COLLECTION_CHANGED
  then
    apply()
  elseif event == obs.OBS_FRONTEND_EVENT_SCRIPTING_SHUTDOWN
    or event == obs.OBS_FRONTEND_EVENT_SCENE_COLLECTION_CHANGING
  then
    tearing_down = true
  end
end

function script_description()
  return "Captures screens only while the virtual camera runs and system "
    .. "audio only while recording, so the macOS screen recording "
    .. "indicator shows only then. System audio capture sources are "
    .. "removed from scenes and the audio mixer meanwhile."
end

function script_load(settings)
  script_settings = settings
  obs.obs_frontend_add_event_callback(on_event)

  -- On OBS startup and scene collection switch scripts are loaded before
  -- scenes, and FINISHED_LOADING / SCENE_COLLECTION_CHANGED follows.
  -- A current scene means the script was added at runtime.
  local scene = obs.obs_frontend_get_current_scene()
  if scene then
    obs.obs_source_release(scene)
    apply()
  end
end

function script_unload()
  -- The script is removed or reloaded: give the sources back.
  if not tearing_down then
    for_each_source(SCREEN_ID, unpark_screen)
    unpark_audio()
  end
end
