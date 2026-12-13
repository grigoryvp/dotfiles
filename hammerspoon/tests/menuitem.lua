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
replaceHs(hs.menubar, "new", function(_, name)
  local item = HsMenubar:new()
  function item:setMenu(submenu) menus[name] = submenu end
  return item
end)
local mi = menuitem:new()
restoreHs()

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
-- The graph items open the same menu
assert(menus.cpu == m)
m[3].fn({}, m[3])
m[3].fn({}, m[3])
assert(checks[1] == true and checks[2] == false and #checks == 2)
assert(m[3].checked == false)
mi:setSubmenuItemEnabled(2, true)
assert(m[1].disabled == false)
