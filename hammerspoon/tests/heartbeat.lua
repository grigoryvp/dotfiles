-- Tests of pings, graphs and heartbeat, run by hammerspoon/test.lua after
-- its own.

local function near(a, b)
  return math.abs(a - b) < 1e-9
end


-- Clock in seconds, App:new() takes the first heartbeat time from it
local now = 1000
replaceHs(hs.timer, "absoluteTime", function() return now * 1e9 end)
local ticks = {active = 0, idle = 100}
replaceHs(hs.host, "cpuUsageTicks", function()
  return {overall = {active = ticks.active, idle = ticks.idle}}
end)


-- Graphs are newest first
local a = App:new()
local g = a:cpuGraphFromLoadHistory({1.0, 0.35, 0.15, 0.05})
assert(#g == 4)
assert(near(g[1].val, 0.125) and g[1].color.green == 1 and not g[1].color.red)
assert(near(g[2].val, 0.375))
assert(g[2].color.red == 1 and g[2].color.green == 1)
assert(near(g[3].val, 0.625))
assert(g[3].color.red == 1 and g[3].color.green == 0.5)
assert(near(g[4].val, 1.0) and g[4].color.red == 1 and not g[4].color.green)

a.heartbeatCounter = 0
g = a:netGraphFromIcmpHistory({
  {timeSend = 0, timeRecv = 0.025},
  {timeSend = 0, timeRecv = 0.125},
  {timeSend = 0, timeRecv = 0.35},
  {timeSend = 0, timeRecv = 1.25},
  {timeSend = 0, timeRecv = 2.5},
  {timeSend = 0},
  {error = true},
})
assert(#g == 7)
-- No reply, an error and a reply after 2 s are grey of alternating height
for i = 1, 3 do
  assert(g[i].color.blue == 0.5)
end
assert(g[1].val ~= g[2].val and g[1].val == g[3].val)
assert(near(g[4].val, 0.875) and g[4].color.red == 1 and not g[4].color.green)
assert(near(g[5].val, 0.625) and g[5].color.green == 0.5)
assert(near(g[6].val, 0.375))
assert(g[6].color.red == 1 and g[6].color.green == 1)
assert(near(g[7].val, 0.125) and g[7].color.green == 1 and not g[7].color.red)


local h = {}
now = 10
a:icmpPingToHistory(h, "sendPacket", nil, 7)
now = 10.03
a:icmpPingToHistory(h, "receivedPacket", nil, 7)
a:icmpPingToHistory(h, "receivedPacket", nil, 99)
assert(#h == 1 and h[1].seq == 7)
assert(near(h[1].timeRecv - h[1].timeSend, 0.03))
for seq = 101, 125 do
  a:icmpPingToHistory(h, "sendPacketFailed", nil, seq)
end
assert(#h == a.maxIcmpHistory)
assert(h[#h].seq == 125 and h[1].seq == 125 - a.maxIcmpHistory + 1)


h = {}
now = 100
a:stdOutPingToHistory(h,
  "64 bytes from 1.1.1.1: icmp_seq=11029 ttl=52 time=34.453 ms\n")
assert(near(h[1].timeRecv, 100))
assert(near(h[1].timeRecv - h[1].timeSend, 0.034453))
a:stdOutPingToHistory(h, "Request timeout for icmp_seq 460\n")
assert(h[2].error and not h[2].timeRecv)
a:stdOutPingToHistory(h, "PING 1.1.1.1 (1.1.1.1): 56 data bytes\n")
assert(h[3].error)


-- One second later on a redraw beat that is not a big timeout, unless
-- counter is given
local function beat(app, battery, counter)
  now = now + app.heartbeatsPerSec * app.heartbeatInterval
  app.battery = battery
  app.heartbeatCounter = counter or app.heartbeatsPerSec - 1
  app:onHeartbeat()
  return app.menuItem
end


local function icon(item)
  return item._widgets[#item._widgets].text
end


now = 1000
local b = App:new()
b.showBatteryTime = true
assert(beat(b, 50)._suffix == "50 ")
for _ = 2, 45 do
  beat(b, 50)
end
-- Sleep: the beat after the gap doesn't count
now = now + 100
beat(b, 50)
for _ = 1, 45 do
  beat(b, 50)
end
-- 90 s per percent, 49 * 90 s = 1h 13m 30s
local item = beat(b, 49)
assert(item._suffix == "49 (1h 13m)")
assert(icon(item) == "🔋")
-- Charging clears the history
assert(beat(b, 50)._suffix == "50 ")
for _ = 1, 3 do
  beat(b, 50)
end
-- A jump is not a discharge rate
assert(beat(b, 47)._suffix == "47 ")
assert(icon(beat(b, 20)) == "🪫")
assert(icon(beat(b, 21)) == "🔋")
b.isOnPower = true
assert(icon(beat(b, 21)) == "🔌")

-- Full charge and "battery care" at 80% aren't discharge
for _, full in ipairs({100, 80}) do
  local c = App:new()
  c.showBatteryTime = true
  for _ = 1, 5 do
    beat(c, full)
  end
  assert(beat(c, full - 1)._suffix == tostring(full - 1) .. " ")
end

local p = App:new()
assert(beat(p, 5)._suffix == "5  ")


local function dockItem(title, badge, running)
  return {attributeValue = function(_, name)
    if name == "AXTitle" then return title end
    if name == "AXStatusLabel" then return badge end
    if name == "AXIsApplicationRunning" then return running end
  end}
end


local n = App:new()
n.indicateNewMsg = true
n.dockItems = {}
for _, title in ipairs({"iTerm", "Linear", "Notion", "HEY", "Slack",
    "Yandex Telemost", "WhatsApp", "Mail", "Mimestream", "Telegram"}) do
  table.insert(n.dockItems, dockItem(title, "1", true))
end
-- Discord's "•" is for channel messages
table.insert(n.dockItems, dockItem("Discord", "•", true))
-- The big timeout finds the dock items; letters flash every 10th beat
assert(beat(n, 50, n.heartbeatsInBigTimeout - 1)._prefix
  == "T E e W y S H N L t")
n.discordDock = dockItem("Discord", "12", true)
assert(beat(n, 50, 9)._prefix == "T E e W y S H D N L t")
assert(beat(n, 50, 14)._prefix == (" "):rep(21))
n.indicateNewMsg = false
n.indicateMissedMsgApps = true
n.tgDock = dockItem("Telegram", nil, false)
n.slackDock = nil
assert(beat(n, 50, 19)._prefix == "T͓ S͓")


local cpu = App:new()
cpu.battery = 50
cpu.heartbeatCounter = 0
cpu:onHeartbeat()
-- Unchanged ticks give no load, and not a redraw beat leaves the item
assert(#cpu.cpuLoadHistory == 0)
assert(cpu.menuItem._suffix == nil)
local beats = cpu.maxCpuLoadHistory + 2
for i = 1, beats do
  ticks.active = ticks.active + i
  ticks.idle = ticks.idle + 100 - i
  cpu.heartbeatCounter = 0
  cpu:onHeartbeat()
end
assert(#cpu.cpuLoadHistory == cpu.maxCpuLoadHistory)
assert(near(cpu.cpuLoadHistory[1], 3 / 100))
assert(near(cpu.cpuLoadHistory[#cpu.cpuLoadHistory], beats / 100))

restoreHs()
