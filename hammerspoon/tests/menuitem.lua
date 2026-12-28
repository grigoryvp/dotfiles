-- Tests of menuitem, run by hammerspoon/test.lua after its own.

local c1 = {red = 1}
local c2 = {green = 1}
local elements, width = menuitem.graphElements(
  {{val = 0, color = c1}, {val = 0.5, color = c2}, {val = 5, color = c1}},
  20, 10, 5, 24)
assert(width == 42)
assert(#elements == 5)
assert(elements[1].action == "fill" and elements[2].action == "stroke")
for i = 1, 2 do
  local f = elements[i].frame
  assert(f.x == 10 and f.y == 5 and f.w == 42 and f.h == 24)
end
-- Bars are clamped to [2, height - 2]
local bars = {{11, 26, 2}, {13, 17, 11}, {15, 6, 22}}
for i, bar in ipairs(bars) do
  local f = elements[i + 2].frame
  assert(f.x == bar[1] and f.y == bar[2] and f.h == bar[3] and f.w == 2)
end
assert(elements[4].fillColor == c2)


local menus = {}
local clicks = {}
local created = {}
replaceHs(hs.menubar, "new", function(_, name)
  table.insert(created, name)
  local item = HsMenubar:new()
  function item:setMenu(submenu) menus[name] = submenu end
  function item:setClickCallback(fn) clicks[name] = fn end
  -- As in Hammerspoon, the item is created anew without the callback
  function item:returnToMenuBar() clicks[name] = nil end
  function item:frame() return {x = 10, y = 0, w = 20, h = 24} end
  return item
end)
local mi = menuitem:new()
-- The graph canvases are not tested here
replaceHs(menuitem, "itemFrame", function() return nil end)
-- The items left of the battery are created on their first show, in the
-- order of showing, so macOS places each left of the previous ones
assert(#created == 1 and created[1] == "battery")
mi:setGraph({}, 10)
mi:setNetGraphs({}, {}, 10)
mi:setTask("x")
mi:setAttention("3d")
mi:update()
local order = {"battery", "cpu", "inet", "router", "task", "attention"}
assert(#created == #order)
for i, name in ipairs(order) do assert(created[i] == name) end
-- Hidden and shown back, an item is not created anew
mi:setTask(nil)
mi:update()
mi:setTask("x")
mi:update()
assert(#created == #order)
mi:setTask(nil)
mi:setAttention(nil)
mi:setNetGraphs(nil, nil)
mi:update()

mi:addSubmenuItem("Turn on lights", function() end, 2)
mi:addSubmenuSeparator()
local checks = {}
mi:addSubmenuCheckbox("Indicate", false, function(checked)
  table.insert(checks, checked)
end)
mi:setSubmenuItemTitle(2, "Turn on lights (2)")
mi:setSubmenuItemEnabled(2, false)
local m = menus.battery
assert(#m == 3)
assert(m[1].title == "Turn on lights (2)" and m[1].disabled == true)
assert(m[2].title == "-")
-- The CPU graph opens the same menu, the ping graphs open the
-- observability window as the ears do
assert(menus.cpu == m)
assert(menus.router == nil and menus.inet == nil)
m[3].fn({}, m[3])
m[3].fn({}, m[3])
assert(checks[1] == true and checks[2] == false and #checks == 2)
assert(m[3].checked == false)
mi:setSubmenuItemEnabled(2, true)
assert(m[1].disabled == false)
-- An item created after the menu is set gets it too
mi:update()
assert(menus.prefix == nil)
mi:setPrefix("1")
mi:update()
assert(menus.prefix == m)

local earClicks = {}
mi:setEarClickCallback(function(isLeft, anchor)
  table.insert(earClicks, {isLeft = isLeft, anchor = anchor})
end)
-- Shown after the callback is set, as on start
mi._attentionItem:show("3d")
mi._taskItem:show("x")
mi:setNetGraphs({}, {}, 10)
replaceHs(hs.mouse, "getCurrentScreen", function() return "screen" end)
for _, name in ipairs({"attention", "router", "task", "inet"}) do
  clicks[name]()
end
restoreHs()
assert(#earClicks == 4)
assert(earClicks[1].isLeft and earClicks[2].isLeft)
assert(not earClicks[3].isLeft and not earClicks[4].isLeft)
local anchor = earClicks[2].anchor
assert(anchor.x == 20 and anchor.y == 24 and anchor.screen == "screen")
