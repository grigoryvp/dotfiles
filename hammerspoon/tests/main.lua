-- Tests of main.lua, run by hammerspoon/test.lua after its own.

-- Starts the HTTP router of `app` on a fake server; requests are passed as
-- tables since hs.json.decode is the identity
local server = {}
local function startServer(app)
  replaceHs(hs, "httpserver", {new = function()
    return {
      setInterface = function(_, value) server.interface = value end,
      setPort = function(_, value) server.port = value end,
      setCallback = function(_, fn) server.callback = fn end,
      start = function() server.started = true end,
    }
  end})
  replaceHs(hs.json, "decode", function(body) return body end)
  app:startHttpServer()
  return function(json)
    local text, code = server.callback("POST", "/", {}, json)
    return code, text
  end
end


-- Every request Karabiner sends is understood by the router
local app = App:new()
local calls = {}
for _, name in ipairs({
  "_paste", "_clipCopy", "_clipPaste", "_wndClose", "_setWndFrame",
  "_moveWndToScreen", "clickDockItemByNum", "clickDockItemByName",
  "showSymbolPicker", "shortenUrlInClipboard", "tgTypeUsername",
  "chromeToggleTabs", "copyAxTree", "tgNextSearchResult",
  "tgRemoveFromFolderAndNext"
}) do
  app[name] = function(_, ...) table.insert(calls, {name, ...}) end
end
local noPress = {doAXPress = function() end}
app.slackDock, app.mailDock, app.linearDock = noPress, noPress, noPress
replaceHs(hs.application, "open", function(name)
  assert(name == "Google Chrome")
  return {
    getMenuItems = function()
      return {{AXTitle = "Profiles", AXChildren = {{
        {AXTitle = "A"}, {AXTitle = "B"}, {AXTitle = "C"}
      }}}}
    end,
    selectMenuItem = function(_, path) table.insert(calls, path) end,
  }
end)
local request = startServer(app)
assert(server.interface == "localhost" and server.port == "2020")
assert(server.started)

local file = io.open(testSrcDir .. "../karabiner/karabiner.json")
local karabiner = file:read("a")
file:close()
local seen = {}
for raw in karabiner:gmatch("localhost:2020 %-d '(.-)'") do
  local body = raw:gsub("\\(.)", "%1")
  local json = {}
  for k, v in body:gmatch('"([%w_]+)"%s*:%s*"([^"]*)"') do json[k] = v end
  for k, v in body:gmatch('"([%w_]+)"%s*:%s*(%-?%d+)') do
    json[k] = tonumber(v)
  end
  seen[json.command] = true
  local code, text = request(json)
  assert(code == 200, tostring(json.command) .. ": " .. tostring(text) ..
    " for " .. body)
end
assert(seen.switch_app and seen.wnd_move and seen.paste and seen.wnd_close)

calls = {}
assert(request({command = "switch_app", app_index = 0}) == 200)
assert(calls[1][1] == "clickDockItemByNum" and calls[1][2] == 1)
calls = {}
assert(request({command = "switch_web_profile", profile_index = 1}) == 200)
assert(calls[1][1] == "Profiles" and calls[1][2] == "B")
calls = {}
assert(request({command = "paste_date_tag"}) == 200)
assert(calls[1][1] == "_paste" and calls[1][2]:match("^#%d%d%d%d$"))
calls = {}
assert(request({command = "paste_date"}) == 200)
assert(calls[1][1] == "_paste" and
  calls[1][2]:match("^%d%d%d%d%.%d%d%.%d%d$"))
assert(request("") == 400)
assert(request({command = "unknown"}) == 400)
restoreHs()


-- wnd_move with the real window code
local function frameStr(frame)
  return ("%g,%g,%g,%g"):format(frame.x, frame.y, frame.w, frame.h)
end
local function newScreen(x, y, w, h)
  return {frame = function() return {x = x, y = y, w = w, h = h} end}
end
local axApp = {AXEnhancedUserInterface = true}
local mainScreen = newScreen(0, 25, 1000, 800)
local frames, enhancedOnSet = {}, {}
local wnd = {
  frame = function() return {x = 250, y = 225, w = 500, h = 400} end,
  screen = function() return mainScreen end,
  application = function() return {} end,
  setTopLeft = function() end,
  setFrame = function(_, frame)
    table.insert(frames, frameStr(frame))
    table.insert(enhancedOnSet, axApp.AXEnhancedUserInterface)
  end,
}
replaceHs(hs.axuielement, "applicationElement", function() return axApp end)
replaceHs(hs.window, "frontmostWindow", function() return wnd end)
replaceHs(hs.screen, "allScreens", function()
  return {mainScreen, newScreen(1000, 0, 2000, 1000)}
end)
request = startServer(App:new())
for dir, expected in pairs({
  full = "0,25,1000,800", left = "0,25,500,800", right = "500,25,500,800",
  top = "0,25,1000,400", bottom = "0,425,1000,400",
  top_left = "0,25,500,400", top_right = "500,25,500,400",
  bottom_left = "0,425,500,400", bottom_right = "500,425,500,400",
  -- Position and size relative to the screen are kept
  screen_right = "1500,250,1000,500",
}) do
  frames, enhancedOnSet = {}, {}
  assert(request({command = "wnd_move", dir = dir}) == 200)
  assert(#frames == 1 and frames[1] == expected, dir .. ": " ..
    tostring(frames[1]))
  -- Enhanced UI animates and breaks setFrame
  assert(enhancedOnSet[1] == false and axApp.AXEnhancedUserInterface == true)
end
frames = {}
assert(request({command = "wnd_move", dir = "screen_left"}) == 200)
assert(#frames == 0)
restoreHs()


-- Hotkeys count only apps to the right of the settings app in the dock
local pressed = {}
local function dockItem(title, role)
  return {
    AXTitle = title,
    AXRoleDescription = role or "application dock item",
    doAXPress = function() table.insert(pressed, title) end,
  }
end
for _, separator in ipairs({"System Settings", "System Preferences"}) do
  app = App:new()
  app.dockItems = {
    dockItem("Telegram"), dockItem("Downloads", "folder dock item"),
    dockItem(separator), dockItem("Safari"),
    dockItem("Docs", "folder dock item"), dockItem("iTerm"),
  }
  pressed = {}
  app:clickDockItemByNum(1)
  app:clickDockItemByNum(2)
  app:clickDockItemByNum(3)
  assert(table.concat(pressed, ",") == "Safari,iTerm")
end
pressed = {}
app:clickDockItemByName("iTerm")
app:clickDockItemByName("Docs")
assert(table.concat(pressed, ",") == "iTerm")


local function closeLog(bundleId, enabled, tabCount)
  local log = {}
  local wndApp = {
    bundleID = function() return bundleId end,
    pid = function() return 42 end,
    findMenuItem = function(_, name)
      return {enabled = enabled[name] or false}
    end,
    selectMenuItem = function(_, name) table.insert(log, name) end,
  }
  replaceHs(hs.window, "frontmostWindow", function()
    return {
      application = function() return wndApp end,
      tabCount = function() return tabCount or 0 end,
      close = function() table.insert(log, "close") end,
    }
  end)
  replaceHs(hs.eventtap, "keyStroke", function(mods, key, _, target)
    assert(target == wndApp)
    table.insert(log, table.concat(mods) .. key)
  end)
  replaceHs(hs, "osascript", {javascript = function(script)
    table.insert(log, script)
    return true
  end})
  App:new():_wndClose()
  restoreHs()
  return table.concat(log, ",")
end
local safari = "com.apple.Safari"
assert(closeLog(safari, {["Close Tab"] = true}) == "Close Tab")
-- Safari can't close its last tab, so a blank one replaces it
assert(closeLog(safari, {["Save As..."] = true}) ==
  "New Tab,Show Previous Tab,Close Tab")
assert(closeLog(safari, {}) == "")
assert(closeLog("com.microsoft.VSCode", {}) == "⌃w")
assert(closeLog("com.google.Chrome", {}) ==
  "Application(42).windows[0].activeTab.close()")
assert(closeLog("com.googlecode.iterm2", {}) == "⌥⌘w")
assert(closeLog("other", {}, 2) == "⌘w")
assert(closeLog("other", {["Close Editor"] = true, ["Close Tab"] = true}) ==
  "Close Editor")
assert(closeLog("other", {["Close Tab"] = true}) == "Close Tab")
assert(closeLog("other", {}) == "close")


-- Pasting goes through the clipboard and restores it afterwards
local boards, changes = {}, 0
local function setBoard(name, data)
  boards[name or ""] = data
  if not name then changes = changes + 1 end
end
replaceHs(hs, "pasteboard", {
  readAllData = function(name) return boards[name or ""] end,
  writeAllData = setBoard,
  setContents = function(text) setBoard(nil, {text = text}) end,
  uniquePasteboard = function() return "temp" end,
  deletePasteboard = function(name) boards[name] = nil end,
  changeCount = function() return changes end,
  typesAvailable = function() return {image = boards[""].image ~= nil} end,
})
local strokes, timers = {}, {}
local target = {}
replaceHs(hs.eventtap, "keyStroke", function(mods, key, _, to)
  table.insert(strokes, {table.concat(mods) .. key, to})
end)
replaceHs(hs.timer, "doAfter", function(delay, fn)
  table.insert(timers, {delay = delay, fn = fn})
end)
app = App:new()
setBoard(nil, {text = "old"})
app:_paste("hi", target)
assert(boards[""].text == "hi")
assert(strokes[1][1] == "⌘v" and strokes[1][2] == target)
assert(#timers == 1 and timers[1].delay == 0.1)
timers[1].fn()
assert(boards[""].text == "old" and boards.temp == nil)

app:_paste("hi", target)
setBoard(nil, {text = "user"})
timers[2].fn()
assert(boards[""].text == "user" and boards.temp == nil)
restoreHs()


app = App:new()
app:setSrcDir(testSrcDir)
app:loadSymbols()
assert(#app.symbols > 100)
assert(app.symbols[1][1] == "😊" and app.symbols[1][2] == "smile")
for _, symbol in ipairs(app.symbols) do
  assert(symbol[1] ~= "" and not symbol[1]:find("^#"))
  assert(symbol[2] and symbol[2] ~= "")
end


-- The VK token comes from ~/.env in the format configure_macos.sh writes it
local file = assert(io.open(testSrcDir .. "../configure_macos.sh"))
local configure = file:read("a")
file:close()
local envFormat = configure:match("printf '(export VK_SHORTENER_TOKEN=%%s\\n)'")
assert(envFormat)
local envPath = os.tmpname()
file = assert(io.open(envPath, "w"))
file:write("export ANKIMCP_API_KEY=x\n")
file:write(envFormat:gsub("\\n", "\n"):format("t&k"))
file:close()
app = App:new()
app:loadSecrets(envPath)
os.remove(envPath)
assert(app.vkToken == "t&k")
app:loadSecrets(envPath)
assert(app.vkToken == nil)

local alerts, posts, clipboard = {}, {}, nil
replaceHs(hs, "alert", {show = function(text) table.insert(alerts, text) end})
replaceHs(hs, "http", {
  encodeForQuery = function(text)
    return (text:gsub("[^%w]", function(c)
      return ("%%%02X"):format(c:byte())
    end))
  end,
  asyncPost = function(url, _, _, fn) table.insert(posts, {url, fn}) end,
})
replaceHs(hs.json, "decode", function(body) return body end)
replaceHs(hs.pasteboard, "setContents", function(text) clipboard = text end)
app:_shortenUrl("https://a.b/c")
assert(#posts == 0 and alerts[1] == "No VK_SHORTENER_TOKEN in ~/.env")
app.vkToken = "t&k"
app:_shortenUrl("https://a.b/c")
assert(#posts == 1)
assert(posts[1][1]:find("?url=https%3A%2F%2Fa%2Eb%2Fc&", 1, true))
assert(posts[1][1]:find("&access_token=t%26k&", 1, true))
posts[1][2](200, {response = {short_url = "https://vk.cc/x"}})
assert(clipboard == "https://vk.cc/x" and alerts[2] == "Success")
restoreHs()
