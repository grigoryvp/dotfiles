-- Tests of observability, run by hammerspoon/test.lua after its own.
require "observabilityui"

-- Fields of the hs mock and of the modules replaced by a test
local stubs = {}

local function stub(tbl, key, value)
  table.insert(stubs, {tbl, key, tbl[key]})
  tbl[key] = value
end

local clock = 1000

-- Runs "fn" on empty observability state at "clock" 1000, then restores
-- all the stubs.
local function test(fn)
  clock = 1000
  stub(hs.timer, "secondsSinceEpoch", function() return clock end)
  for _, key in ipairs({"_tasks", "_notifications", "_log", "_stmts"}) do
    stub(observability, key, {})
  end
  stub(observability, "_listeners", {})
  stub(observability, "_seq", 0)
  stub(observability, "_db", nil)
  fn()
  for i = #stubs, 1, -1 do
    local tbl, key, value = table.unpack(stubs[i])
    tbl[key] = value
  end
  stubs = {}
end

local function noop() end

local function texts(lines)
  local result = {}
  for _, line in ipairs(lines) do
    table.insert(result, line.text)
  end
  return table.concat(result, ",")
end

local function ids(items)
  local result = {}
  for _, item in ipairs(items) do
    table.insert(result, item.id)
  end
  return table.concat(result, ",")
end

local function readSource(name)
  local file = assert(io.open(testSrcDir .. name))
  local text = file:read("a")
  file:close()
  return text
end

-- The set of the captures and its size
local function captures(text, pattern)
  local set, count = {}, 0
  for value in text:gmatch(pattern) do
    if not set[value] then
      set[value] = true
      count = count + 1
    end
  end
  return set, count
end

local function assertSubset(sub, super, what)
  for value in pairs(sub) do
    assert(super[value], what .. ": " .. value)
  end
end


-- start() loads the state from SQLite and writes each change with as many
-- values as its statement has parameters.
test(function()
  local rows = {
    ["SELECT * FROM tasks"] = {
      {id = "b", seq = 7, source = "s", state = "running", start_sec = 1},
      {id = "a", seq = 3, source = "s", state = "success", start_sec = 1},
    },
    ["SELECT * FROM notifications"] = {
      {id = "n", source = "s", text = "N", create_sec = 1, update_sec = 1},
    },
  }
  -- Newest first, as the query asks
  local logRows = {
    {time = 3, source = "s", text = "c"},
    {time = 2, source = "s", text = "b"},
    {time = 1, source = "s", text = "a"},
  }
  local binds = 0
  local closed = false
  local execCode = 0
  local db = {
    exec = function() return execCode end,
    errmsg = function() return "fake" end,
    close = function() closed = true end,
    nrows = function(_, query)
      local list = rows[query]
      if query:match("FROM log ORDER BY id DESC LIMIT 500$") then
        list = logRows
      end
      assert(list, query)
      local i = 0
      return function()
        i = i + 1
        return list[i]
      end
    end,
    prepare = function(_, text)
      local _, params = text:gsub("%?", "")
      return {
        bind_values = function(_, ...)
          assert(select("#", ...) == params, text)
          binds = binds + 1
        end,
        step = function() return hs.sqlite3.DONE end,
        reset = noop,
      }
    end,
  }
  local dir = nil
  stub(hs.fs, "mkdir", function(path) dir = path end)
  stub(hs, "sqlite3", {OK = 0, DONE = 101, open = function() return db end})

  observability:start("/cache/o/o.db")
  assert(dir == "/cache/o" and observability._db == db)
  assert(observability._seq == 7)
  assert(observability._tasks.a.state == "success")
  assert(observability:hasNotifications())
  assert(texts(observability._log) == "a,b,c")
  observability:taskStart("new", "s", "New")
  assert(observability._tasks.new.seq == 8)
  assert(observability:latestTask().id == "new")
  observability:log("s", "d")
  observability:taskProgress("new", "s", nil, "step")
  observability:taskFinish("new", "s", nil, true)
  observability:deleteTask("new")
  observability:clearTasks()
  observability:notify("m", "s", "M")
  observability:deleteNotification("m")
  observability:clearNotifications()
  observability:clearLog()
  -- Each of the 10 changes above is written
  assert(binds == 10)

  -- Without the schema the state is only in memory
  observability._db = nil
  observability._tasks = {}
  observability._log = {}
  execCode = 1
  observability:start("/cache/o/o.db")
  assert(observability._db == nil and closed)
  assert(next(observability._tasks) == nil)
  observability:log("s", "x")
  assert(observability:notify("n", "s", "x"))
  assert(#observability:state().log == 1 and binds == 10)
end)


-- The log tail in memory is capped; its changes go to the listeners.
test(function()
  local kinds = {}
  observability:onChange(function(kind) table.insert(kinds, kind) end)
  for i = 1, 501 do
    observability:log("test", tostring(i))
  end
  local log = observability:state().log
  assert(#log == 500 and log[1].text == "2" and log[500].text == "501")
  assert(#kinds == 501 and kinds[501] == "log")
  observability:clearLog()
  assert(#observability:state().log == 0)
  assert(#kinds == 502 and kinds[502] == "log")
end)


-- Notifications are upserted by id; an unchanged one wakes nobody.
test(function()
  local changes = 0
  observability:onChange(function() changes = changes + 1 end)
  assert(observability:notify("n", "s", "a"))
  clock = 1100
  assert(observability:notify("n", "s", "b"))
  local item = observability._notifications.n
  assert(item.create_sec == 1000 and item.update_sec == 1100)
  assert(item.text == "b")
  assert(observability:notify("n", "other", "b"))
  assert(observability._notifications.n.source == "other")
  local before = changes
  clock = 1200
  assert(not observability:notify("n", "other", "b"))
  assert(observability._notifications.n.update_sec == 1100)
  -- Sources retract every minute
  observability:deleteNotification("absent")
  assert(changes == before)
  -- Deleted by the user, it comes back with the next post
  observability:deleteNotification("n")
  assert(not observability:hasNotifications())
  assert(observability:notify("n", "s", "b"))
  assert(observability:hasNotifications())
  observability:notify("m", "s", "c")
  observability:clearNotifications()
  assert(not observability:hasNotifications())
  assert(#observability:state().notifications == 0)
end)


-- Task updates keep the start and the order; nil keeps the old values.
test(function()
  local changes = 0
  observability:onChange(function() changes = changes + 1 end)
  observability:taskStart("a", "s", "A", "x")
  local seq = observability._tasks.a.seq
  clock = 1100
  observability:taskProgress("a", "s", nil, nil)
  local task = observability._tasks.a
  assert(task.start_sec == 1000 and task.seq == seq)
  assert(task.title == "A" and task.text == "x" and task.update_sec == 1100)
  observability:taskStart("b", "s", "B")
  observability:taskProgress("a", "s", nil, "step")
  clock = 1200
  observability:taskFinish("a", "s", nil, true, nil)
  assert(task.state == "success" and task.text == "step")
  assert(task.finish_sec == 1200 and task.start_sec == 1000)
  assert(task.seq == seq and task.title == "A")
  -- The latest is the latest started, whatever the start time
  observability._tasks.a.start_sec = 9999
  assert(observability:latestTask().id == "b")
  assert(observability:latestTask(true).id == "b")
  local before = changes
  observability:deleteTask("absent")
  assert(changes == before)
end)


-- state(): tasks and notifications newest first, the log oldest first.
test(function()
  for _, id in ipairs({"t1", "t2", "t3"}) do
    observability:taskStart(id, "s", id)
  end
  -- An update doesn't move a task
  observability:taskFinish("t1", "s", nil, true)
  assert(ids(observability:state().tasks) == "t3,t2,t1")
  observability:notify("n1", "s", "a")
  clock = 1100
  observability:notify("n2", "s", "b")
  clock = 1200
  observability:notify("n1", "s", "c")
  assert(ids(observability:state().notifications) == "n2,n1")
  observability:log("s", "a")
  observability:log("s", "b")
  assert(texts(observability:state().log) == "a,b")
end)


-- Validation of the HTTP commands.
test(function()
  local commands = observabilityCommands
  local function code(name, json) return select(2, commands[name](json)) end
  assert(code("task_progress", {id = "p", source = "t"}) == 400)
  assert(observability._tasks.p == nil)
  assert(code("task_start", {id = "s", source = "t"}) == 200)
  assert(observability._tasks.s.state == "running")
  assert(code("task_start", {id = "s2", source = "t", title = 1}) == 400)
  assert(observability._tasks.s2 == nil)
  assert(code("notify", {id = "n", source = "t", text = "x"}) == 200)
  assert(observability._notifications.n.text == "x")
  assert(code("retract", {id = "n"}) == 200)
  assert(observability._notifications.n == nil)
  local alerts = {}
  stub(hs, "alert", {show = function(text) table.insert(alerts, text) end})
  assert(code("alert", {}) == 400)
  assert(code("alert", {text = "x"}) == 200)
  assert(#alerts == 1 and alerts[1] == "x")
end)


-- The HTTP router passes the observability commands and rejects the rest.
test(function()
  local callback = nil
  stub(hs, "httpserver", {
    new = function()
      return {
        setInterface = noop,
        setPort = noop,
        start = noop,
        setCallback = function(_, fn) callback = fn end,
      }
    end,
  })
  local decoded = {
    fragment = 1,
    nope = {command = "nope"},
    start = {command = "task_start", id = "h", source = "t"},
    progress = {command = "task_progress", id = "h", source = "t"},
  }
  -- As hs.json.decode, fails on what isn't JSON
  stub(hs.json, "decode", function(body)
    return assert(decoded[body], "invalid JSON")
  end)
  stub(app, "httpServer", nil)
  app:startHttpServer()
  local function code(body) return select(2, callback(nil, "/", {}, body)) end
  assert(code("") == 400)
  assert(code("fragment") == 400)
  assert(code("nope") == 400)
  assert(code("start") == 200 and observability._tasks.h.state == "running")
  assert(code("progress") == 400)
end)


-- The stale config check: the loaded files changed after the load.
test(function()
  local dir = "/cfg/hs/"
  local mtimes = {
    [dir .. "a.lua"] = 2000,
    [dir .. "test.lua"] = 2000,
    [dir .. "b.html"] = 2000,
    [dir .. "README.md"] = 2000,
    [dir .. "z.lua"] = 500,
    [dir .. "../symbols.csv"] = 2000,
  }
  local files = {
    ".", "..", "a.lua", "test.lua", "b.html", "README.md", "z.lua", "gone.lua",
  }
  stub(hs.fs, "dir", function(path)
    assert(path == dir)
    local i = 0
    return function()
      i = i + 1
      return files[i]
    end
  end)
  stub(hs.fs, "attributes", function(path, key)
    assert(key == "modification")
    return mtimes[path]
  end)
  local check = nil
  stub(hs.timer, "doEvery", function(_, fn)
    check = fn
    return {}
  end)
  stub(observability, "_staleTimer", nil)
  local function text()
    local item = observability._notifications["hammerspoon.stale"]
    return item and item.text
  end

  observability:startStaleCheck(dir, 1000)
  assert(text() ==
    "Hammerspoon config changed: a.lua, b.html, symbols.csv. Reload it")
  -- Deleted by the user, it comes back while the config is stale
  observability:deleteNotification("hammerspoon.stale")
  check()
  assert(text())
  -- Only the tests and a file saved at the load time
  for path in pairs(mtimes) do
    mtimes[path] = 500
  end
  mtimes[dir .. "test.lua"] = 2000
  mtimes[dir .. "a.lua"] = 1000
  check()
  assert(text() == nil)
end)


-- The ear timer: seconds, then minutes, hours and days, and the seconds
-- until the text changes.
test(function()
  observability:taskStart("t", "s", "T")
  local cases = {
    {0, "0", 1},
    {59.5, "59", 0.5},
    {60, "1m", 60},
    {3599, "59m", 1},
    {3600, "1h", 3600},
    {86399, "23h", 1},
    {86400, "1d", 86400},
  }
  for _, case in ipairs(cases) do
    observability._tasks.t.start_sec = 1000 - case[1]
    local text, wait = notch:_attention(1000)
    assert(text == case[2] and wait == case[3], case[2])
  end
end)


-- The left ear: the latest running task, else the notifications; the right
-- one: the latest task, finished or not.
test(function()
  observability:notify("n", "s", "x")
  local text, wait = notch:_attention(1000)
  assert(text == "🔔" and wait == nil)
  observability:taskStart("a", "s", "A")
  observability._tasks.a.start_sec = 0
  observability:taskStart("b", "s", "B")
  observability._tasks.b.start_sec = 900
  assert(notch:_attention(1000) == "1m")
  observability:taskFinish("b", "s", nil, false, "boom")
  assert(notch:_attention(1000) == "16m")
  assert(notch:_taskIcon(1000) == "⚠️")
  observability:taskStart("c", "s", "C")
  local icon, iconWait = notch:_taskIcon(1000)
  assert(icon == "⌛" and iconWait == nil)
  observability:deleteTask("c")
  icon, iconWait = notch:_taskIcon(1599)
  assert(icon == "⚠️" and iconWait == 1)
end)


-- The app menus reaching under an ear narrow it.
test(function()
  local screen = {
    fullFrame = function() return {x = 0, y = 0, w = 1728, h = 1117} end,
  }
  stub(notch, "_notches", {
    {screen = screen, left = 771.5, right = 956.5, height = 32},
  })
  stub(notch, "_earWidth", 80)
  stub(notch, "_narrow", {left = false, right = false})
  stub(notch, "_narrowByApp", {})
  -- The canvases need more of hs.canvas than the mock has
  local renders = 0
  stub(notch, "_render", function() renders = renders + 1 end)
  stub(notch, "_deleteEars", noop)
  local frames = {}
  local function element(attributes)
    return {attributeValue = function(_, name) return attributes[name] end}
  end
  stub(hs.axuielement, "applicationElement", function()
    local items = {}
    for _, frame in ipairs(frames) do
      table.insert(items, element({AXFrame = frame}))
    end
    return element({AXMenuBar = element({AXChildren = items})})
  end)
  local function overlap(x, w, y, left, right)
    frames = {{x = x, y = y, w = w, h = 24}}
    local result = notch:_menuOverlap({})
    assert(result.left == left and result.right == right, x .. "," .. y)
  end
  overlap(277, 346, 0, false, false)
  -- Ends where the left ear starts: 771.5 - 80
  overlap(600, 91.5, 0, false, false)
  overlap(680, 20, 0, true, false)
  overlap(960, 20, 0, false, true)
  -- Starts where the right ear ends: 956.5 + 80
  overlap(1036.5, 60, 0, false, false)
  -- Below the menu bar of the screen
  overlap(680, 20, 32, false, false)

  local frontApp = {bundleID = function() return "x" end}
  frames = {{x = 680, y = 0, w = 20, h = 24}}
  notch:_checkMenus(frontApp)
  assert(notch._narrow.left and not notch._narrow.right and renders == 1)
  -- Cached by app
  frames = {}
  notch:_checkMenus(frontApp)
  assert(notch._narrow.left and renders == 1)
  notch._narrowByApp = {}
  notch:_checkMenus(frontApp)
  assert(not notch._narrow.left and renders == 2)
end)


-- _render(): a narrowed side is empty, the redraw is at the nearest change.
test(function()
  local function ear() return {{}, {}} end
  stub(notch, "_ears", {{left = ear(), right = ear()}})
  stub(notch, "_narrow", {left = false, right = false})
  stub(notch, "_timer", nil)
  stub(hs.styledtext, "new", function(text) return text end)
  local delays = {}
  stub(hs.timer, "doAfter", function(delay)
    table.insert(delays, delay)
    return {stop = noop}
  end)
  local pair = notch._ears[1]
  observability:taskStart("r", "s", "R")
  observability._tasks.r.start_sec = 1000 - 125
  notch:_render()
  assert(pair.left[2].text == "2m" and pair.right[2].text == "⌛")
  assert(#delays == 1 and delays[1] == 55)
  notch._narrow = {left = true, right = false}
  notch:_render()
  assert(pair.left[2].text == "" and pair.right[2].text == "⌛")
  notch._narrow = {left = false, right = false}
  -- Nothing ticks: no timer
  observability:deleteTask("r")
  observability:notify("n", "s", "x")
  notch:_render()
  assert(pair.left[2].text == "🔔" and pair.right[2].text == "")
  assert(#delays == 2)
  observability:taskStart("r", "s", "R")
  observability._tasks.r.start_sec = 1000 - 30.25
  observability:taskStart("f", "s", "F")
  observability:taskFinish("f", "s", nil, true)
  observability._tasks.f.finish_sec = 1000 - 599.5
  notch:_render()
  assert(pair.right[2].text == "✅")
  assert(#delays == 3 and delays[3] == 0.5)
end)


-- Without the notch the ear texts and the ping graphs go to the menu bar,
-- and back to the ears when a notch appears.
test(function()
  stub(notch, "_notches", {})
  local app = App:new()
  app:startBatteryWatcher()
  local menu = app.menuItem
  observability:notify("n", "s", "x")
  -- Every 5th heartbeat draws
  app.heartbeatCounter = 4
  app:onHeartbeat()
  assert(menu._attentionItem._shown == "🔔" and menu._taskItem._shown == nil)
  assert(menu._inetItem._graph and menu._routerItem._graph)
  observability:taskStart("r", "s", "R")
  app.heartbeatCounter = 9
  app:onHeartbeat()
  assert(menu._attentionItem._shown == "0" and menu._taskItem._shown == "⌛")
  notch._notches = {{}}
  app.heartbeatCounter = 14
  app:onHeartbeat()
  assert(menu._attentionItem._shown == nil and menu._taskItem._shown == nil)
  assert(menu._inetItem._graph == nil and menu._routerItem._graph == nil)
  notch._notches = {}
  app.heartbeatCounter = 19
  app:onHeartbeat()
  assert(menu._attentionItem._shown == "0" and menu._taskItem._shown == "⌛")
  assert(menu._inetItem._graph and menu._routerItem._graph)
end)


-- A fake window: shown or not, its frame and the JS it ran
local function fakeView()
  local view = {visible = false, js = {}}
  function view:isVisible() return self.visible end
  function view:hide() self.visible = false end
  function view:show() self.visible = true end
  function view:frame(f) self.shownFrame = f end
  function view:evaluateJavaScript(js) table.insert(self.js, js) end
  return view
end


-- The window toggles by the ears.
test(function()
  local view = fakeView()
  stub(observabilityui, "_view", view)
  stub(observabilityui, "_tab", "notifications")
  stub(observabilityui, "_hiddenSec", 0)
  stub(hs, "focus", noop)
  stub(hs.json, "encode", function() return "{}" end)
  local screen = {
    fullFrame = function() return {x = 0, y = 0, w = 1728, h = 1117} end,
  }
  local function at(x) return {x = x, y = 32, screen = screen} end

  observabilityui:toggle("tasks", at(1700))
  assert(view.visible and observabilityui._tab == "tasks")
  assert(view.shownFrame.x == 1728 - 480 and view.shownFrame.y == 32)
  assert(view.js[#view.js] == "showTab('tasks')")
  -- The ear of the open tab closes it
  clock = 1010
  observabilityui:toggle("tasks", at(864))
  assert(not view.visible)
  -- The same click took the focus from the window, which hid it
  clock = 1010.1
  observabilityui:toggle("tasks", at(10))
  assert(not view.visible)
  clock = 1010.5
  observabilityui:toggle("tasks", at(10))
  assert(view.visible and view.shownFrame.x == 0)
  -- The other ear switches the tab
  observabilityui:toggle("notifications", at(864))
  assert(view.visible and observabilityui._tab == "notifications")
  assert(view.js[#view.js] == "showTab('notifications')")
  -- The focus loss doesn't keep the other ear from opening it
  clock = 1020
  observabilityui:_hide()
  clock = 1020.1
  observabilityui:toggle("tasks", at(864))
  assert(view.visible and view.shownFrame.x == 864 - 240)
  -- The tab chosen in the window counts
  observabilityui:_onMessage({action = "tab", tab = "log"})
  observabilityui:toggle("tasks", at(864))
  assert(view.visible and observabilityui._tab == "tasks")
  observabilityui:toggle("tasks", at(864))
  assert(not view.visible)
end)


-- The window's buttons change the state.
test(function()
  observability:taskStart("r", "s", "R")
  observability:taskStart("r2", "s", "R2")
  observability:taskStart("done", "s", "D")
  observability:taskFinish("done", "s", nil, true)
  observability:notify("n", "s", "x")
  observability:log("s", "line")
  local function counts()
    local state = observability:state()
    return #state.tasks .. "," .. #state.notifications .. "," .. #state.log
  end
  observabilityui:_onMessage({action = "clear", kind = "bogus"})
  observabilityui:_onMessage({action = "delete", kind = "bogus", id = "r"})
  assert(counts() == "3,1,1")
  observabilityui:_onMessage({action = "delete", kind = "task", id = "r"})
  assert(observability._tasks.r == nil and counts() == "2,1,1")
  observabilityui:_onMessage({action = "clear", kind = "tasks"})
  assert(ids(observability:state().tasks) == "r2")
  observabilityui:_onMessage({action = "delete", kind = "notification", id = "n"})
  assert(not observability:hasNotifications())
  observability:notify("n", "s", "x")
  observabilityui:_onMessage({action = "clear", kind = "notifications"})
  assert(not observability:hasNotifications())
  observabilityui:_onMessage({action = "clear", kind = "log"})
  assert(counts() == "1,0,0")
end)


-- What the window's JS sends is handled in Lua, and what Lua calls is in JS.
test(function()
  local html = readSource("observability.html")
  local ui = readSource("observabilityui.lua")
  local init = readSource("init.lua")
  local sent, sentCount = captures(html, 'send%(%{action: "(%w+)"')
  assert(sentCount >= 4)
  assertSubset(sent, captures(ui, 'body%.action == "(%w+)"'), "action")
  local function handledKinds(action)
    local branch = ui:match('body%.action == "' .. action .. '" then(.-)\n  e')
    return captures(branch, 'body%.kind == "(%w+)"')
  end
  local deleted, deletedCount = captures(html, 'closeButton%("(%w+)"')
  assert(deletedCount >= 2)
  assertSubset(deleted, handledKinds("delete"), "delete kind")
  -- Clear sends the tab as the kind
  local tabs, tabCount = captures(html, 'data%-tab="(%w+)"')
  assert(tabCount >= 2)
  assertSubset(tabs, handledKinds("clear"), "clear kind")
  assert(html:find("function render(", 1, true))
  assert(html:find("function showTab(", 1, true))
  assert(ui:find('"render("', 1, true) and ui:find([["showTab(']], 1, true))
  -- The ears open the tabs by these names
  local left, right = init:match('toggle%(isLeft and "(%w+)" or "(%w+)"')
  assert(left and right)
  assertSubset({[left] = true, [right] = true}, tabs, "tab")
end)


-- The fields the window's JS reads are in the state.
test(function()
  local html = readSource("observability.html")
  observability:taskStart("ok", "src", "OK")
  observability:taskFinish("ok", "src", nil, true)
  observability:taskStart("f", "src", "T", "x")
  observability:taskFinish("f", "src", nil, false, "y")
  observability:notify("n", "s", "t")
  observability:log("s", "l")
  observability:taskStart("run", "src", "R")
  local state = observability:state()
  local objects = {
    task = state.tasks[2],
    item = state.notifications[1],
    line = state.log[1],
  }
  assert(objects.task.id == "f")
  for name, object in pairs(objects) do
    local fields, count = captures(html, "%f[%w]" .. name .. "%.([%w_]+)")
    assert(count >= 3, name)
    for field in pairs(fields) do
      assert(object[field] ~= nil, name .. "." .. field)
    end
  end
  local encoded = nil
  stub(hs.json, "encode", function(value)
    encoded = value
    return "{}"
  end)
  stub(observabilityui, "_view", fakeView())
  observabilityui:_render()
  local fields, count = captures(html, "%f[%w]state%.([%w_]+)")
  assert(count >= 4)
  for field in pairs(fields) do
    assert(encoded[field] ~= nil, "state." .. field)
  end
  local icons = captures(html:match("const icons = {(.-)}"), "(%w+):")
  local states, stateCount = {}, 0
  for _, task in ipairs(state.tasks) do
    if not states[task.state] then
      states[task.state] = true
      stateCount = stateCount + 1
    end
  end
  assert(stateCount == 3)
  assertSubset(states, icons, "icon")
end)
