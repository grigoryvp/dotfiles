-- TODO: change ICMP to TCP since ICMP works while TCP may fail with
--       the "no buffer space available" error.
-- See ./.vscode/settings.json for linter configuration

-- "hs" cli tool for remote communication
require "hs.ipc"

-- Doesn't seem to work
hs.window.animationDuration = 0

function onReadlinkExit(exitCode, stdOut, _)
  local loadSec = os.time()
  if exitCode ~= 0 or not stdOut then
    return print("ERROR: init.lua is not a link within ~/.hammerspoon")
  end
  local srcDir = stdOut:match("(.+/)") or "./"
  -- init.lua is linked, rest of the files are in the original dir
  package.path = package.path .. ";" .. srcDir .. "?.lua"

  require "helpers"
  require "observability"
  require "observabilityui"
  require "netstat"
  require "elgato"
  require "menuitem"
  require "gm"
  require "main"
  require "notch"
  require "usage"

  -- The subscriptions go right of the battery
  local cacheDir = os.getenv("HOME") .. "/.cache/grigoryvp-observability"
  observability:start(cacheDir .. "/observability.db")
  app = App:new(function() usage:createItem() end)
  notch:start(app.maxIcmpHistory)
  observability:startStaleCheck(srcDir, loadSec)
  observabilityui:start(srcDir)
  notch:setClickCallback(function(isLeft, anchor)
    observabilityui:toggle(isLeft and "notifications" or "tasks", anchor)
  end)
  app.menuItem:setAttentionClickCallback(function(anchor)
    observabilityui:toggle("notifications", anchor)
  end)
  app.menuItem:setTaskClickCallback(function(anchor)
    observabilityui:toggle("tasks", anchor)
  end)
  app:setSrcDir(srcDir)
  usage:start(srcDir)
  app:registerMouse()
  app:loadSettings()
  app:loadSecrets(os.getenv("HOME") .. "/.env")
  app:loadSymbols()
  app:createMenu()
  app:restartInetPingInt()
  app:restartInetPingExt()
  app:startBatteryWatcher()
  app:startNetworkWatcher()
  app:startHeartbeat()
  app:startHttpServer()
  app:startApplicationWatcher()
end

local srcFile = debug.getinfo(1).source:match("@?(.*)")
-- Global, so the task isn't collected before its callback
task = hs.task.new("/usr/bin/readlink", onReadlinkExit, {srcFile})
task:start()
