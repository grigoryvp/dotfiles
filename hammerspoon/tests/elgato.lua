-- Tests of elgato, run by hammerspoon/test.lua after its own.

assert(elgato:_isControlled("Elgato Key Light Front Left"))
assert(elgato:_isControlled("Rear Right"))
assert(not elgato:_isControlled("Desk Left"))
assert(not elgato:_isControlled("Front Center"))
assert(not elgato:_isControlled("Key Light Front Left 2"))
assert(not elgato:_isControlled("foo"))


local function service(name, address, type)
  return {
    type = function() return type or "_elg._tcp." end,
    name = function() return name end,
    addresses = function() return {address} end,
    port = function() return 9123 end,
    resolve = function(self, _, callback) callback(self, "resolved") end,
  }
end


-- Each event is {domain, isAdvertised, service}
local function update(events)
  replaceHs(hs, "bonjour", {new = function()
    return {findServices = function(_, _, handler)
      for _, event in ipairs(events) do
        handler(nil, event[1], event[2], event[3], false)
      end
    end}
  end})
  elgato:update()
  restoreHs()
end


local rearRight = service("Key Light Rear Right", "10.0.0.6")
update({
  {"local.", true, service("Key Light Front Left", "10.0.0.5")},
  {"local.", true, rearRight},
  {"local.", true, service("Desk Lamp", "10.0.0.7")},
  {"local.", true, service("X Front Left", "10.0.0.8", "_http._tcp.")},
  {"error", true, nil},
})
assert(elgato:lightsCount() == 2)
local light = elgato._lights["Key Light Front Left"]
assert(light.address == "10.0.0.5" and light.port == 9123)
update({{"local.", false, rearRight}})
assert(elgato:lightsCount() == 1)
assert(elgato._lights["Key Light Rear Right"] == nil)
elgato._lights = {}
