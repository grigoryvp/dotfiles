-- The hammerspoon dir; tests read sources from it and run tests/*.lua
testSrcDir = nil


function curDirToModuleSearchPath()
  local srcFile = debug.getinfo(1).source:match("@?(.*)")
  testSrcDir = srcFile:match("(.+[/\\])") or "./"
  package.path = package.path .. ";" .. testSrcDir .. "?.lua"
end


-- Fields of the hs mock (or of any table) replaced by area tests, restored
-- by restoreHs()
local savedHs = {}
function replaceHs(module, name, value)
  table.insert(savedHs, {module, name, module[name]})
  module[name] = value
end


function restoreHs()
  for i = #savedHs, 1, -1 do
    local module, name, value = table.unpack(savedHs[i])
    module[name] = value
  end
  savedHs = {}
end


HsMenubar = {}
function HsMenubar:new()
  return setmetatable({
  }, {__index = self})
end


function HsMenubar:setIcon(image, isMonocolorTemplate)
end


function HsMenubar:setMenu(submenu)
end


function HsMenubar:frame()
end


function HsMenubar:setTitle(title)
end


function HsMenubar:imagePosition(position)
end


function HsMenubar:removeFromMenuBar()
end


function HsMenubar:returnToMenuBar()
end


function HsMenubar:autosaveName(name)
end


HsEchoRequest = {}
function HsEchoRequest:new(addr)
  return setmetatable({
    _addr = addr,
    _isRunning = false,
  }, {__index = self})
end


function HsEchoRequest:setCallback(handler)
  if handler then
    handler(self, "didStart", "1.1.1.1")
  end
end


function HsEchoRequest:start()
  self._isRunning = true
end


function HsEchoRequest:stop()
  self._isRunning = false
end


function HsEchoRequest:isRunning()
  return self._isRunning
end


function HsEchoRequest:sendPayload()
end


HsEvent = {}
function HsEvent:new()
  return setmetatable({
  }, {__index = self})
end


function HsEvent:getProperty(name)
  if name == hs.eventtap.event.properties.mouseEventDeltaX then
    return 1
  elseif name == hs.eventtap.event.properties.mouseEventDeltaY then
    return 1
  elseif name == hs.eventtap.event.properties.mouseEventButtonNumber then
    return 5
  else
    assert(false)
  end
end


HsEventtap = {}
function HsEventtap:new(event, handler)
  handler(HsEvent:new())
  return setmetatable({
  }, {__index = self})
end


function HsEventtap:start()
end


function HsEventtap:stop()
end


HsAppSubelement = {}
function HsAppSubelement:new(attributes)
  local object = {}
  for k, v in pairs(attributes) do
    object[k] = v
  end
  return setmetatable(object, {__index = self})
end


function HsAppSubelement:doAXPress()
end


HsAppElement = {}
function HsAppElement:new()
  return setmetatable({
    AXChildren = {{
      AXChildren = {
        HsAppSubelement:new({
          AXRoleDescription = "application dock item",
          AXTitle = "System Preferences",
        }),
        HsAppSubelement:new({
          AXRoleDescription = "application dock item",
          AXTitle = "foo",
        }),
      }
    }},
  }, {__index = self})
end


HsApplication = {}
function HsApplication:new()
  return setmetatable({
  }, {__index = self})
end


function HsApplication:bundleID()
  return "com.apple.Safari"
end


function HsApplication:findMenuItem(name)
  return {}
end


function HsApplication:selectMenuItem(name)
end


HsWindow = {}
function HsWindow:new(screen)
  return setmetatable({
    _screen = screen
  }, {__index = self})
end


function HsWindow:frame()
  return {x = 0, y = 0, w = 100, h = 100}
end


function HsWindow:setFrame(frame, duration) end


function HsWindow:application()
  return HsApplication:new()
end


function HsWindow:screen()
  return self._screen
end


function HsWindow:setTopLeft(x, y) end


HsScreen = {}
function HsScreen:new()
  return setmetatable({
  }, {__index = self})
end


function HsScreen:frame()
  return {x = 0, y = 0, w = 100, h = 100}
end


HsTask = {}
function HsTask:new(hs, app, callback, args)
  return setmetatable({
    _hs = hs,
    _app = app,
    _callback = callback,
    _args = args
  }, {__index = self})
end


function HsTask:start()
  self._callback(self._hs._taskMockExitCode, self._hs._taskMockStdOut)
end


function HsTask:isRunning()
  return false
end


HsCanvas = {}
function HsCanvas:new(props)
  return setmetatable({
  }, {
    _props = props,
    __index = self,
    __len = function()
      return 0
    end,
  })
end


function HsCanvas:insertElement(props, element)
end


function HsCanvas:size(props)
end


function HsCanvas:imageFromCanvas()
end


function HsCanvas:delete()
end


Bonjour = {}
function Bonjour:new()
  return setmetatable({
  }, {
    __index = self,
  })
end


function Bonjour:findServices(type, handler)
  browserObject = self
  domain = nil
  isAdvertised = false
  serviceObject = {
    type = function()
      return "_elg._tcp."
    end,
    name = function()
      return "foo"
    end,
  }
  isMoreExpected = false
  handler(
    browserObject,
    domain,
    isAdvertised,
    serviceObject,
    isMoreExpected
  )
end


Hs = {}
function Hs:new()
  local screen = HsScreen:new()
  local this = {}
  this._taskMockExitCode = 0
  this._taskMockStdOut = ""
  this.console = {
    clearConsole = function() end,
  }
  this.canvas = {
    new = function(props)
      return HsCanvas:new(props)
    end,
  }
  this.menubar = {
    new = function()
      return HsMenubar:new()
    end,
    imagePositions = {imageLeft = 2},
  }
  this.host = {
    cpuUsageTicks = function()
      return {
        overall = {
          active = 0,
          idle = 100,
        },
      }
    end,
  }
  this.timer = {
    absoluteTime = function()
      return 0
    end,
    secondsSinceEpoch = function()
      return 1000
    end,
    doAfter = function(delay, handler) end,
    doEvery = function(interval, handler) end,
    usleep = function(interval) end
  }
  this.axuielement = {
    applicationElement = function(app)
      return HsAppElement:new()
    end,
  }
  this.hotkey = {
    bind = function(modifiers, hotkey, handler)
      handler()
    end,
  }
  this.network = {
    ping = {
      echoRequest = function(addr)
        return HsEchoRequest:new(addr)
      end,
    },
    primaryInterfaces = function()
      return nil, nil
    end,
  }
  this.eventtap = {
    event  = {
      types = {
        otherMouseDragged = 1,
      },
      properties = {
        mouseEventDeltaX = 0,
        mouseEventDeltaY = 1,
        mouseEventButtonNumber = 2,
      },
      newScrollEvent = function(event, props, type) end,
    },
    new = function(event, handler)
      return HsEventtap:new(event, handler)
    end,
  }
  this.window = {
    frontmostWindow = function()
      return HsWindow:new(screen)
    end,
  }
  this.pasteboard = {
    readString = function()
      return ""
    end,
    setContents = function(content) end,
  }
  this.mouse = {
    absolutePosition = function(position) end,
  }
  this.task = {
    _mock = function(exitCode, stdOut)
      this._taskMockExitCode = exitCode
      this._taskMockStdOut = stdOut
    end,
    new = function(app, callback, args)
      return HsTask:new(this, app, callback, args)
    end,
  }
  this.battery = {
    percentage = function()
      return 100
    end,
    isCharging = function()
      return true
    end,
    isCharged = function()
      return true
    end,
    watcher = {
      new = function(handler)
        return {start = function() end}
      end,
    },
  }
  this.styledtext = {
    new = function(text, props) end
  }
  this.fs = {
    attributes = function(path) end
  }
  this.settings = {
    get = function(name) end,
    set = function(name, val) end,
  }
  this.application = {
    find = function(name) end
  }
  this.screen = {
    primaryScreen = function()
      return HsScreen:new()
    end,
    allScreens = function()
      return {HsScreen:new()}
    end
  }
  this.json = {
    read = function()
      return {}
    end
  }
  this.drawing = {
    getTextDrawingSize = function(text)
      return {w=1, h=1}
    end
  }
  this.bonjour = {
    new = function()
      return Bonjour:new()
    end
  }
  return setmetatable(this, {__index = self})
end


function Hs:application(name)
  return nil
end


curDirToModuleSearchPath()
hs = Hs:new()
require "main"
require "menuitem"
require "notch"
require "helpers"
require "observability"
require "netstat"
require "elgato"
require "gm"
require "usage"

app = App:new()
assert(
  table.concat(app:ipStrToList("192.168.0.1")) ==
  table.concat({192, 168, 0, 1}))
app:getDockItems()
app:clickDockItemByNum(1)
app:clickDockItemByName("foo")
app:registerMouse()
history = {}
app:icmpPingToHistory(history, "didStart")
app:icmpPingToHistory(history, "didFail", "error")
app:icmpPingToHistory(history, "sendPacket", nil, 1)
assert(#history == 1)
app:icmpPingToHistory(history, "receivedPacket", nil, 1)
app:icmpPingToHistory(history, "receivedUnexpectedPacket", nil)
app:restartInetPingInt()
app:restartRouterPingInt()
app:netGraphFromIcmpHistory(history)
app:cpuGraphFromLoadHistory({1, 2, 3})
app:startBatteryWatcher()
app:onHeartbeat()
app:startTimer(5 * 60)
projects = {
  {text = "yandex-go"},
  {text = "🔐 yandex-cards-go", subText = "gitlab.com"},
  {text = "other", subText = "yandexgo.example"},
  {text = "unrelated"}
}
found = gm:_filterChoices(projects, " YandexGo ")
assert(#found == 3)
assert(found[1].text == "other")
assert(found[2].text == "yandex-go")
assert(found[3].text == "🔐 yandex-cards-go")
found = gm:_filterChoices(projects, "yandex go")
assert(#found == 2 and found[1].text == "yandex-go")
assert(#gm:_filterChoices(projects, "") == 4)
assert(#gm:_filterChoices(projects, "zzz") == 0)
assert(gm:_filterChoices(projects, "cards")[1].text == "🔐 yandex-cards-go")
found = gm:_filterChoices({{text = "No worktrees", unfiltered = true}}, "x")
assert(#found == 1)
found = gm:_filterChoices({{text = "b-go"}, {text = "a-go"}}, "go")
assert(found[1].text == "b-go" and found[2].text == "a-go")

observability:taskProgress("orphan", "test", nil, "step")
assert(observability._tasks.orphan.state == "running")
observability:taskFinish("lost", "test", "gm X", false, "boom")
assert(observability._tasks.lost.state == "error")
assert(observability._tasks.lost.title == "gm X")
observability:taskProgress("lost", "test", nil, "late")
assert(observability._tasks.lost.state == "error")
assert(observability._tasks.lost.text == "boom")
assert(observability:latestTask().id == "lost")
assert(observability:latestTask(true).id == "orphan")
observability:clearTasks()
assert(observability._tasks.orphan and not observability._tasks.lost)
assert(observability:notify("test.n", "test", "hi"))
assert(not observability:notify("test.n", "test", "hi"))
assert(observability:hasNotifications())
observability:deleteNotification("test.n")
assert(not observability:hasNotifications())
observability:log("test", "line")
assert(#observability:state().log == 1)

observability:taskStart("timer", "test", "T")
observability._tasks.timer.start_sec = 1000 - 125
local text, wait = notch:_attention(1000)
assert(text == "2m" and wait == 55)
observability._tasks.timer.start_sec = 1000 - 3 * 24 * 60 * 60
assert(notch:_attention(1000) == "3d")
observability:taskFinish("timer", "test", nil, true)
observability:deleteTask("orphan")
assert(notch:_attention(1000) == nil)
assert(notch:_taskIcon(1000) == "✅")
assert(notch:_taskIcon(1000 + 10 * 60) == nil)

local commands = observabilityCommands
local _, code = commands.task_finish({id = "http", source = "test"})
assert(code == 400)
_, code = commands.task_finish({id = "http", source = "test", ok = true})
assert(code == 200 and observability._tasks.http.state == "success")
assert(select(2, commands.notify({id = "x", source = "test"})) == 400)
assert(select(2, commands.log({source = "test", text = 1})) == 400)
assert(select(2, commands.retract({id = "x"})) == 200)

-- Tests of each area live in tests/, which Hammerspoon doesn't load. They
-- may extend the hs mock above, but restore anything they replace.
for _, name in ipairs({
  "gm", "observability", "main", "heartbeat", "telegram", "menu", "helpers",
  "menuitem", "netstat", "elgato", "init", "notch", "usage",
}) do
  dofile(testSrcDir .. "tests/" .. name .. ".lua")
end
