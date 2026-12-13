-- Tests of init.lua wiring, run by hammerspoon/test.lua after its own.

-- init.lua can't run here, so the calls it makes are checked to exist
require "observabilityui"
local file = assert(io.open(testSrcDir .. "init.lua"))
local src = file:read("a")
file:close()

local modules = {
  app = App,
  App = App,
  ["app.menuItem"] = menuitem,
  observability = observability,
  observabilityui = observabilityui,
  notch = notch,
  usage = usage,
}
local calls = 0
for object, method in src:gmatch("([%w_.]+):([%w_]+)%(") do
  local module = modules[object]
  if module then
    assert(type(module[method]) == "function", object .. ":" .. method)
    calls = calls + 1
  end
end
assert(calls > 0)

local requires = 0
for name in src:gmatch('require%s*"([^"]+)"') do
  if not name:find(".", 1, true) then
    local found = io.open(testSrcDir .. name .. ".lua")
    assert(found, name)
    found:close()
    requires = requires + 1
  end
end
assert(requires > 0)
