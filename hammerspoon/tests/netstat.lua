-- Tests of netstat, run by hammerspoon/test.lua after its own.

-- The result stays "unset" if the callback isn't called
local function gatewayOf(exitCode, stdOut)
  hs.task._mock(exitCode, stdOut)
  local result = "unset"
  netstat:get(function(res) result = res end)
  assert(result ~= "unset")
  return result and result.gateway
end


assert(gatewayOf(1, "default 192.168.0.1 UGScIg en0\n") == nil)
assert(gatewayOf(0,
  "Routing tables\n\n" ..
  "Internet:\n" ..
  "Destination Gateway     Flags  Netif Expire\n" ..
  "default     link#22     UCSg   utun4       \n" ..
  "default     192.168.0.1 UGScIg en0         \n" ..
  "1.1.1.1     link#22     UHWIig utun4       \n"
) == "192.168.0.1")
-- VPN and IPv6 defaults are not the router
assert(gatewayOf(0,
  "default 10.0.0.1 UGScg utun4\ndefault fe80::1%en0 UGcIg en0\n") == nil)
assert(gatewayOf(0,
  "default 192.168.1.1 UGScg en0\ndefault 192.168.0.1 UGScIg en0\n") ==
  "192.168.1.1")
hs.task._mock(0, "")
netstat._task = nil


-- netstat hangs sometimes
local now = 0
local terminated = 0
replaceHs(hs.timer, "absoluteTime", function() return now end)
replaceHs(hs.task, "new", function()
  return {
    start = function() end,
    isRunning = function() return true end,
    terminate = function() terminated = terminated + 1 end,
  }
end)
netstat:get(function() end)
assert(netstat:isRunning() and terminated == 0)
now = (netstat.TIMEOUT_SEC + 1) * 1e9
assert(not netstat:isRunning() and terminated == 1)
assert(not netstat:isRunning() and terminated == 1)
restoreHs()
netstat._task = nil
