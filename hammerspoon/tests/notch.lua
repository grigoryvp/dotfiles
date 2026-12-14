-- The notch geometry is read through JXA, which leaks megabytes per call,
-- so it is read once per screen layout
local function newScreen(uuid, w)
  return {
    getUUID = function() return uuid end,
    fullFrame = function() return {string = "0,0," .. w .. ",1000"} end,
  }
end
local screens = {newScreen("A", 1512)}
local jxaCalls = 0
replaceHs(hs.screen, "allScreens", function() return screens end)
replaceHs(hs, "osascript", {javascript = function()
  jxaCalls = jxaCalls + 1
  return true, "[]"
end})
replaceHs(hs.json, "decode", function() return {} end)

notch:_findNotches()
notch:_findNotches()
assert(jxaCalls == 1)
screens = {newScreen("A", 1512), newScreen("B", 2560)}
notch:_findNotches()
assert(jxaCalls == 2)
screens = {newScreen("A", 1800)}
notch:_findNotches()
assert(jxaCalls == 3)
screens = {newScreen("A", 1512)}
notch:_findNotches()
assert(jxaCalls == 3)

restoreHs()
notch._notchesJsonByScreens = {}
notch._screensKey = nil
