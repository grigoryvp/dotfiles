-- Tests of usage, run by hammerspoon/test.lua after its own.

local installed = {}
replaceHs(hs.fs, "attributes", function(path)
  return installed[path] and "file" or nil
end)
replaceHs(hs.fs, "pathToAbsolute", function() end)
replaceHs(hs, "image", {imageFromPath = function(path) return path end})
replaceHs(hs, "caffeinate", {watcher = {
  new = function() return {start = function() end} end,
}})
replaceHs(hs.canvas, "windowLevels", {mainMenu = 24})

local logos = {}
replaceHs(hs.canvas, "new", function()
  local canvas = HsCanvas:new()
  function canvas:level() end
  function canvas:behavior() end
  function canvas:hide() end
  function canvas:replaceElements(elements)
    for _, element in ipairs(elements) do
      if element.type == "image" then
        table.insert(logos, element.image:match("usage%-(%w+)%.svg$"))
      end
    end
  end
  return canvas
end)

local item = HsMenubar:new()
local isShown = true
local itemName = "usage"
local getMenu = nil
function item:setMenu(fn) getMenu = fn end
function item:removeFromMenuBar() isShown = false end
function item:returnToMenuBar() isShown, itemName = true, "Item-0" end
function item:autosaveName(name) itemName = name end
replaceHs(hs.menubar, "new", function() return item end)

-- Commands don't finish until the test calls back
local tasks = {}
replaceHs(hs.task, "new", function(path, callback)
  table.insert(tasks, {path = path, callback = callback})
  return {start = function() return true end}
end)
local timers = {}
replaceHs(hs.timer, "doAfter", function(_, fn)
  local timer = {fn = fn, stop = function() end}
  table.insert(timers, timer)
  return timer
end)
local everyMinute = nil
replaceHs(hs.timer, "doEvery", function(_, fn) everyMinute = fn end)

local function titles()
  local found = {}
  for _, line in ipairs(getMenu()) do
    if not line.indent and line.title ~= "-" then
      table.insert(found, line.title)
    end
  end
  return table.concat(found, " ")
end


local agy = "/opt/homebrew/bin/agy"
local claude = os.getenv("HOME") .. "/.local/bin/claude"

-- Only the installed clients are drawn, listed and polled
installed[agy] = true
usage:createItem()
usage:start("/src/")
assert(isShown)
assert(table.concat(logos, " ") == "gemini")
assert(titles() == "Antigravity Refresh now")
assert(#tasks == 1 and tasks[1].path == agy)

-- A client installed later appears in its place, and the one being polled
-- isn't polled twice
installed[claude] = true
logos = {}
everyMinute()
assert(table.concat(logos, " ") == "claude gemini")
assert(titles() == "Claude Antigravity Refresh now")
assert(#tasks == 2 and tasks[2].path == "/usr/bin/security")

-- A client that is back before its next poll isn't polled at once
tasks[1].callback(1, "")
local agyTimer = timers[#timers]
installed[agy] = nil
everyMinute()
assert(titles() == "Claude Refresh now")
installed[agy] = true
everyMinute()
assert(titles() == "Claude Antigravity Refresh now")
assert(#tasks == 2)

-- A removed client isn't polled anymore, until it is installed again
installed[agy] = nil
agyTimer.fn()
everyMinute()
assert(#tasks == 2)
installed[agy] = true
everyMinute()
assert(#tasks == 3 and tasks[3].path == agy)

-- Without clients the item is hidden, and keeps its name when it is back
installed = {}
everyMinute()
assert(not isShown)
installed[agy] = true
everyMinute()
assert(isShown and itemName == "usage")

restoreHs()
