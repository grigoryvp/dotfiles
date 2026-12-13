-- Tests of menu and symbol picker, run by hammerspoon/test.lua after its own.

local settings = {indicateNewMsg = true}
replaceHs(hs.settings, "get", function(name) return settings[name] end)
replaceHs(hs.settings, "set", function(name, value) settings[name] = value end)
local app = App:new()
local restarts = {}
local pingRestarts = {
  "restartRouterPingInt", "restartRouterPingExt",
  "restartInetPingInt", "restartInetPingExt"
}
for _, name in ipairs(pingRestarts) do
  app[name] = function() restarts[name] = (restarts[name] or 0) + 1 end
end
-- Same order as init.lua, so the menu shows the saved state
app:loadSettings()
app:createMenu()

local entries = {}
for _, entry in ipairs(app.menuItem._submenu) do
  entries[entry.title] = entry
end
assert(entries["Indicate new messages"].checked == true)
-- onHeartbeat() updates these entries by id
assert(entries["Turn on lights"].id == app.MENU_LIGHTS_ON)
assert(entries["Turn off lights"].id == app.MENU_LIGHTS_OFF)
assert(entries["Load passwords"].id == app.MENU_LOAD_PASS)

local checkboxes = {
  ["Indicate new messages"] = "indicateNewMsg",
  ["Indicate missed messenger apps"] = "indicateMissedMsgApps",
  ["Ping router (internal)"] = "pingRouterInt",
  ["Ping router (external)"] = "pingRouterExt",
  ["Ping internet (internal)"] = "pingInetInt",
  ["Ping internet (external)"] = "pingInetExt",
  ["Show battery time"] = "showBatteryTime",
  ["Keep brightness"] = "keepBrightness",
}
for title, field in pairs(checkboxes) do
  local entry = entries[title]
  local was = app[field]
  entry.fn({}, entry)
  assert(app[field] == not was, title)
end
for _, name in ipairs(pingRestarts) do
  assert(restarts[name] == 1, name)
end

local reloaded = App:new()
reloaded:loadSettings()
for _, field in pairs(checkboxes) do
  assert(reloaded[field] == app[field], field)
end
assert(reloaded.indicateNewMsg == false)
restoreHs()


local choosers = {}
replaceHs(hs, "chooser", {new = function(onSelect)
  local chooser = {onSelect = onSelect, visible = false}
  function chooser:choices(rows) self.rows = rows end
  function chooser:query(text) self.text = text end
  function chooser:isVisible() return self.visible end
  function chooser:show() self.visible = true end
  table.insert(choosers, chooser)
  return chooser
end})
local hotkeys = {}
replaceHs(hs.hotkey, "new", function()
  local hotkey = {enabled = false}
  function hotkey:enable() self.enabled = true end
  function hotkey:disable() self.enabled = false end
  table.insert(hotkeys, hotkey)
  return hotkey
end)
local layout = "Russian"
replaceHs(hs, "keycodes", {
  currentLayout = function() return layout end,
  setLayout = function(name) layout = name end,
})
local window = {focused = 0}
function window:focus() self.focused = self.focused + 1 end
local frontApp = {activated = 0}
function frontApp:activate() self.activated = self.activated + 1 end
replaceHs(hs.window, "focusedWindow", function() return window end)
replaceHs(hs.application, "frontmostApplication", function()
  return frontApp
end)
replaceHs(hs.timer, "doAfter", function(_, fn) fn() end)

local function hotkeysEnabled(enabled)
  assert(#hotkeys == 3)
  for _, hotkey in ipairs(hotkeys) do
    assert(hotkey.enabled == enabled)
  end
end


local picker = App:new()
picker.symbols = {{"→", "arrow right"}, {"—", "em dash"}}
local pasted = {}
picker._paste = function(_, text, target)
  table.insert(pasted, {text = text, target = target})
end
picker:showSymbolPicker()
local chooser = choosers[1]
assert(#chooser.rows == 2)
assert(chooser.rows[1].text == "→ arrow right")
assert(chooser.rows[1].symbol == "→")
assert(chooser.visible and chooser.text == "" and layout == "ABC")
hotkeysEnabled(true)

chooser.visible = false
chooser.onSelect({symbol = "→"})
assert(window.focused == 1 and frontApp.activated == 0)
assert(#pasted == 1 and pasted[1].text == "→" and pasted[1].target == frontApp)
assert(layout == "Russian")
hotkeysEnabled(false)
assert(picker.symbolPickerOldWindow == nil)

-- The chooser is reused, and an app without a window is activated back
replaceHs(hs.window, "focusedWindow", function() return nil end)
picker:showSymbolPicker()
assert(#choosers == 1)
hotkeysEnabled(true)
chooser.visible = false
chooser.onSelect(nil)
assert(frontApp.activated == 1 and #pasted == 1)
assert(layout == "Russian")
hotkeysEnabled(false)

-- Showing the visible picker again keeps the layout to restore
picker:showSymbolPicker()
picker:showSymbolPicker()
chooser.visible = false
chooser.onSelect({symbol = "—"})
assert(layout == "Russian")
restoreHs()
