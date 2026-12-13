App = {}
-- See menuitem:new() for "createRight"
function App:new(createRight)
  local inst = setmetatable({
  }, {__index = self})
  inst.srcDir = nil
  inst.menuItem = menuitem:new(createRight)
  inst.MENU_LIGHTS_ON = 2
  inst.MENU_LIGHTS_OFF = 3
  inst.MENU_LOAD_PASS = 4
  inst.lastLightsCount = 0
  inst.lastCpuUsage = hs.host.cpuUsageTicks()
  inst.cpuLoadHistory = {}
  -- Cpu history is smaller to preserve space since only constant load is
  -- of interest
  inst.maxCpuLoadHistory = 10
  inst.routerIcmpHistory = {}
  inst.inetIcmpHistory = {}
  -- Interval, in seconds, to send pings, check cpu load etc.
  inst.heartbeatInterval = 0.2
  inst.heartbeatsPerSec = 5
  inst.heartbeatsInBigTimeout = inst.heartbeatsPerSec * 10
  inst.heartbeatsInMedTimeout = inst.heartbeatsPerSec * 1
  -- Increased on first loop, start with 0 to kick off all % checks
  inst.heartbeatCounter = -1
  inst.heartbeatTime = hs.timer.absoluteTime() / 1000000000
  inst.maxIcmpHistory = 20
  inst.battery = nil
  inst.isOnPower = false
  inst.lastBattery = nil
  inst.secondsSinceBatteryDec = 0
  inst.keepBrightness = false
  inst.indicateNewMsg = false
  -- If enabled will display indicators for messenger apps for which new
  -- message indicators are displayed if these apps are not running (so they
  -- can be started and no new messages are missed).
  inst.indicateMissedMsgApps = false
  -- Keys are the charge amount the decrease is from, values are number
  -- of seconds it took for battery to discharge from that value. Ex, if
  -- key 90 contains value of 1000 that means that it took 1000 seconds for
  -- a battery to discharge from 90 to 89 percents.
  inst.batteryDecHistory = {}
  inst.dockPid = nil
  inst.tgDock = nil
  inst.mimeDock = nil
  inst.mailDock = nil
  inst.heyDock = nil
  inst.slackDock = nil
  inst.discordDock = nil
  inst.waDock = nil
  inst.telemostDock = nil
  inst.notionDock = nil
  inst.linearDock = nil
  inst.itermDock = nil
  inst.vkToken = nil
  inst.tinyurlToken = nil
  -- Can't get if not connected to the network.
  inst.ipv4IfaceName = nil
  inst.lastIp = nil
  -- Set by the network watcher, see onHeartbeat()
  inst.ipCheckNeeded = true
  inst.networkWatcher = nil
  inst.inetIp = "1.1.1.1"
  inst.routerIp = nil
  inst.pingRouterInt = false
  inst.pingRouterExt = false
  inst.pingInetInt = false
  inst.pingInetExt = false
  inst.karabinerState = {}
  inst.symbols = {}
  inst.symbolPicker = nil
  inst.symbolPickerHotkeys = {}
  inst.symbolPickerOldLayout = nil
  -- Named clipboards, keys are slot numbers, values are pasteboard data
  inst.clipboards = {}
  -- Index and full title of the search result we opened in Telegram last
  inst.tgSearchIdx = nil
  inst.tgSearchTitle = nil
  return inst
end


function App:loadSettings()
  self.indicateNewMsg = hs.settings.get("indicateNewMsg")
  self.indicateMissedMsgApps = hs.settings.get("indicateMissedMsgApps")
  self.pingRouterInt = hs.settings.get("pingRouterInt")
  self.pingRouterExt = hs.settings.get("pingRouterExt")
  self.pingInetInt = hs.settings.get("pingInetInt")
  self.pingInetExt = hs.settings.get("pingInetExt")
  self.showBatteryTime = hs.settings.get("showBatteryTime")
  self.keepBrightness = hs.settings.get("keepBrightness")
end


function App:setSrcDir(srcDir)
  self.srcDir = srcDir
end


function App:loadSymbols()
  local file = io.open(self.srcDir .. "../symbols.csv", "r")
  local data = file:read("*all")
  file:close()
  for line in data:gmatch("[^\r\n]+") do
    if not line:find("^%s*#") then
      local symbol = nil
      local name = nil
      for sub in line:gmatch("[^,]+") do
        if not symbol then
          symbol = sub:match("^%s*(.-)%s*$")
        else
          name = sub:match("^%s*(.-)%s*$")
          break
        end
      end
      table.insert(self.symbols, {symbol, name})
    end
  end
end


function App:ipStrToList(ip)
  local items = {}
  for v in (ip):gmatch("[^.]+") do
    table.insert(items, tonumber(v))
  end
  return items
end


function App:clickDockItemByNum(number)
  if not self.dockItems then
    print("Dock items not available, is accessibility access granted?")
    return
  end
  local currentNumber = 1
  local isSeparatorFound = false
  for _, item in ipairs(self.dockItems) do
    if item.AXRoleDescription == "application dock item" then
      -- Hotkeys affect items to the right of user-placed separator
      -- (system preferences for now). To the left are items that are
      -- interested only for notifications.
      if isSeparatorFound then
        if currentNumber == number then
          item:doAXPress()
          return
        end
        currentNumber = currentNumber + 1
      else
        local title = item.AXTitle
        -- Renamed in macOS 13
        if title == "System Preferences" or title == "System Settings" then
          isSeparatorFound = true
        end
      end
    end
  end
  if not isSeparatorFound then
    print("Separator (settings app) not found in dock")
  end
end


function App:clickDockItemByName(name)
  if not self.dockItems then
    print("Dock items not available, is accessibility access granted?")
    return
  end
  for _, item in ipairs(self.dockItems) do
    if item.AXRoleDescription == "application dock item" then
      if item.AXTitle == name then
        item:doAXPress()
        return
      end
    end
  end
  print("App with name '" .. name .. "' not found in dock")
end


function App:startApplicationWatcher()
  local function handler(appName, eventType, appObj)
    if eventType == hs.application.watcher.activated then
    end
  end
  -- For future work
  -- self.applicationWatcher = hs.application.watcher.new(handler)
  -- self.applicationWatcher:start()
end


local function isString(v)
  return type(v) == "string"
end


local function isOptString(v)
  return v == nil or type(v) == "string"
end


local ok = {"", 200, {}}


-- See specs/observability.spec.md. Each returns the HTTP response.
observabilityCommands = {
  log = function(json)
    if not isString(json.source) or not isString(json.text) then
      return "log without source or text", 400, {}
    end
    observability:log(json.source, json.text)
    return table.unpack(ok)
  end,

  task_start = function(json)
    if not isString(json.id) or not isString(json.source)
      or not isOptString(json.title) or not isOptString(json.text) then
      return "task_start without id or source", 400, {}
    end
    observability:taskStart(json.id, json.source, json.title, json.text)
    return table.unpack(ok)
  end,

  task_progress = function(json)
    if not isString(json.id) or not isString(json.source)
      or not isOptString(json.title) or not isString(json.text) then
      return "task_progress without id, source or text", 400, {}
    end
    observability:taskProgress(json.id, json.source, json.title, json.text)
    return table.unpack(ok)
  end,

  task_finish = function(json)
    if not isString(json.id) or not isString(json.source)
      or not isOptString(json.title) or type(json.ok) ~= "boolean"
      or not isOptString(json.text) then
      return "task_finish without id, source or ok", 400, {}
    end
    observability:taskFinish(json.id, json.source, json.title, json.ok,
      json.text)
    return table.unpack(ok)
  end,

  notify = function(json)
    if not isString(json.id) or not isString(json.source)
      or not isString(json.text) then
      return "notify without id, source or text", 400, {}
    end
    observability:notify(json.id, json.source, json.text)
    return table.unpack(ok)
  end,

  retract = function(json)
    if not isString(json.id) then
      return "retract without id", 400, {}
    end
    observability:deleteNotification(json.id)
    return table.unpack(ok)
  end,

  observability_read = function()
    local headers = {["Content-Type"] = "application/json"}
    return hs.json.encode(observability:state()), 200, headers
  end,
}


function App:startHttpServer()
  self.httpServer = hs.httpserver.new()
  self.httpServer:setInterface("localhost")
  self.httpServer:setPort("2020")
  self.httpServer:setCallback(function(request, path, headers, body)
    if body == "" then
      return "json body not found", 400, {}
    end
    local json = hs.json.decode(body)
    if type(json) ~= "table" then
      return "invalid json body", 400, {}
    end
    if json.command == "switch_app" then

      if json.app_index then
        local appIndex = tonumber(json.app_index)
        if not appIndex then
          return "switch_app without app_index", 400, {}
        end
        if appIndex < 0 or appIndex > 10 then
          return "switch_app.app_index not in 0..10 range", 400, {}
        end
        self:clickDockItemByNum(appIndex + 1)
        return "", 200, {}
      elseif json.app_id then
        if json.app_id == "slack" then
          if not self.slackDock then
            return "slack not found in dock", 400, {}
          end
          self.slackDock:doAXPress()
          return "", 200, {}
        elseif json.app_id == "mail" then
          if not self.mailDock then
            return "Mail not found in dock", 400, {}
          end
          self.mailDock:doAXPress()
          return "", 200, {}
        elseif json.app_id == "hey" then
          if not self.heyDock then
            return "HEY not found in dock", 400, {}
          end
          self.heyDock:doAXPress()
          return "", 200, {}
        elseif json.app_id == "notion" then
          if not self.notionDock then
            return "Notion not found in dock", 400, {}
          end
          self.notionDock:doAXPress()
          return "", 200, {}
        elseif json.app_id == "linear" then
          if not self.linearDock then
            return "Linear not found in dock", 400, {}
          end
          self.linearDock:doAXPress()
          return "", 200, {}
        elseif json.app_id == "gpt" then
          self:clickDockItemByName("ChatGPT")
          return "", 200, {}
        elseif json.app_id == "claude" then
          self:clickDockItemByName("Claude")
          return "", 200, {}
        elseif json.app_id == "obs" then
          self:clickDockItemByName("OBS")
          return "", 200, {}
        elseif json.app_id == "zoom" then
          self:clickDockItemByName("Zoom")
          return "", 200, {}
        else
          return "unknown app_id", 400, {}
        end
      else
        return "app not specified", 400, {}
      end

    elseif json.command == "switch_web_profile" then

      local profileIndex = tonumber(json.profile_index)
      if not profileIndex then
        return "switch_web_profile without profile_index", 400, {}
      end
      if profileIndex < 0 or profileIndex > 9 then
        return "switch_web_profile.profile_index not in 0..9 range", 400, {}
      end

      local waitSec = 2
      local browser = hs.application.open("Google Chrome", waitSec)
      if not browser then
        return "failed to activate chrome", 400, {}
      end

      local menu = browser:getMenuItems()
      for _, topLevel in ipairs(menu) do
        if topLevel.AXTitle == "Profiles" then
          for pos, item in ipairs(topLevel.AXChildren[1]) do
            if pos == profileIndex + 1 then
              browser:selectMenuItem({"Profiles", item.AXTitle})
              return "", 200, {}
            end
          end
        end
      end
      return "profile with index " .. profileIndex .. " not found", 400, {}

    elseif json.command == "wnd_move" then

      if json.dir == "full" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        self:_setWndFrame(wnd, screenFrame)
        return "", 200, {}

      elseif json.dir == "left" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x
        frame.y = screenFrame.y
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "right" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x + screenFrame.w / 2
        frame.y = screenFrame.y
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "top" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x
        frame.y = screenFrame.y
        frame.w = screenFrame.w
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "bottom" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x
        frame.y = screenFrame.y + screenFrame.h / 2
        frame.w = screenFrame.w
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "top_left" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x
        frame.y = screenFrame.y
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "top_right" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x + screenFrame.w / 2
        frame.y = screenFrame.y
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "bottom_left" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x
        frame.y = screenFrame.y + screenFrame.h / 2
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif json.dir == "bottom_right" then
        local wnd = hs.window.frontmostWindow()
        if not wnd then return "no wnd", 400, {} end
        local frame = wnd:frame()
        ---@type table
        local screenFrame = wnd:screen():frame()

        frame.x = screenFrame.x + screenFrame.w / 2
        frame.y = screenFrame.y + screenFrame.h / 2
        frame.w = screenFrame.w / 2
        frame.h = screenFrame.h / 2
        self:_setWndFrame(wnd, frame)
        return "", 200, {}

      elseif (
        json.dir == "screen_up" or
        json.dir == "screen_down" or
        json.dir == "screen_left" or
        json.dir == "screen_right"
      ) then

        local wnd = hs.window.frontmostWindow()
        if not wnd then return end

        ---@type table
        -- local primaryScreen = hs.screen.primaryScreen()
        -- local nonprimaryScreen = primaryScreen
        local wndScreen = wnd:screen()
        local wndScreenFrame = wndScreen:frame()
        for _, curScreen in ipairs(hs.screen.allScreens()) do
          local curScreenFrame = curScreen:frame()
          if json.dir == "screen_up" then
            if curScreenFrame.y + curScreenFrame.h <= wndScreenFrame.y then
              self:_moveWndToScreen(wnd, curScreen)
              return "", 200, {}
            end
          elseif json.dir == "screen_down" then
            if curScreenFrame.y >= wndScreenFrame.y + wndScreenFrame.h then
              self:_moveWndToScreen(wnd, curScreen)
              return "", 200, {}
            end
          elseif json.dir == "screen_left" then
            if curScreenFrame.x + curScreenFrame.w <= wndScreenFrame.x then
              self:_moveWndToScreen(wnd, curScreen)
              return "", 200, {}
            end
          elseif json.dir == "screen_right" then
            if curScreenFrame.x >= wndScreenFrame.x + wndScreenFrame.w then
              self:_moveWndToScreen(wnd, curScreen)
              return "", 200, {}
            end
          end
        end
        -- No screen found in that direction
        return "", 200, {}

      else
        return "unknown direction", 400, {}
      end

    elseif json.command == "wnd_close" then
      self:_wndClose()
      return "", 200, {}

    elseif json.command == "paste" then
      if not json.text then
        return "paste without text", 400, {}
      end
      self:_paste(json.text)
      return "", 200, {}

    elseif json.command == "paste_date_tag" then
      self:_paste(os.date("#%m%d"))
      return "", 200, {}

    elseif json.command == "raw_paste" then
      self:_paste(hs.pasteboard.readString())
      return "", 200, {}

    elseif json.command == "clip_copy" then
      local slot = tonumber(json.slot)
      if not slot then
        return "clip_copy without slot", 400, {}
      end
      self:_clipCopy(slot)
      return "", 200, {}

    elseif json.command == "clip_paste" then
      local slot = tonumber(json.slot)
      if not slot then
        return "clip_paste without slot", 400, {}
      end
      self:_clipPaste(slot)
      return "", 200, {}

    elseif json.command == "show_symbol_picker" then
      self:showSymbolPicker()
      return "", 200, {}

    elseif json.command == "shorten_url" then
      self:shortenUrlInClipboard()
      return "", 200, {}

    elseif json.command == "tg_type_username" then
      self:tgTypeUsername()
      return "", 200, {}

    elseif json.command == "chrome_toggle_tabs" then
      self:chromeToggleTabs()
      return "", 200, {}

    elseif json.command == "copy_ax_tree" then
      self:copyAxTree()
      return "", 200, {}

    elseif json.command == "tg_next_search_result" then
      local err, code = self:tgNextSearchResult()
      if err then
        return err, code, {}
      end
      return "", 200, {}

    elseif json.command == "tg_remove_from_folder_and_next" then
      local err, code = self:tgRemoveFromFolderAndNext()
      if err then
        return err, code, {}
      end
      return "", 200, {}

    elseif json.command == "focus_app" then
      local bundleId = json.bundle_id
      if type(bundleId) ~= "string" or bundleId == "" then
        return "focus_app without bundle_id", 400, {}
      end
      if not hs.application.launchOrFocusByBundleID(bundleId) then
        return "app with bundle id " .. bundleId .. " not found", 404, {}
      end
      return "", 200, {}

    elseif json.command == "key_press" then
      local key = json.key
      if type(key) ~= "string" or key == "" then
        return "key_press without key", 400, {}
      end
      if not hs.keycodes.map[key:lower()] then
        return "unknown key " .. key, 400, {}
      end

      local mods = {}
      if json.mods then
        if type(json.mods) ~= "table" then
          return "key_press.mods is not a list", 400, {}
        end
        for _, mod in ipairs(json.mods) do
          if type(mod) ~= "string" then
            return "key_press.mods has a non string item", 400, {}
          end
          table.insert(mods, mod)
        end
      end

      hs.eventtap.keyStroke(mods, key)
      return "", 200, {}

    elseif json.command == "gm_new" then
      gm:showNew()
      return "", 200, {}

    elseif json.command == "gm_archive" then
      gm:showArchive()
      return "", 200, {}

    elseif json.command == "gm_go" then
      if type(json.worktrees) ~= "table" then
        return "gm_go without worktrees", 400, {}
      end
      gm:showGo(json.worktrees)
      return "", 200, {}

    elseif json.command == "gm_rm" then
      if type(json.worktrees) ~= "table" then
        return "gm_rm without worktrees", 400, {}
      end
      gm:showRm(json.worktrees)
      return "", 200, {}

    elseif json.command == "gm_merge" then
      if type(json.worktrees) ~= "table" then
        return "gm_merge without worktrees", 400, {}
      end
      gm:showMerge(json.worktrees, json.active)
      return "", 200, {}

    elseif json.command == "gm_merge_failed" then
      if type(json.worktree) ~= "string" or type(json.reason) ~= "string" then
        return "gm_merge_failed without worktree or reason", 400, {}
      end
      gm:showMergeFailed(json.worktree, json.reason)
      return "", 200, {}

    elseif observabilityCommands[json.command] then
      return observabilityCommands[json.command](json)

    elseif json.command == "gm_rm_confirm" then
      if type(json.worktree) ~= "string" or type(json.reasons) ~= "string" then
        return "gm_rm_confirm without worktree or reasons", 400, {}
      end
      gm:showRmConfirm(json.worktree, json.reasons)
      return "", 200, {}

    else
      return "unknown command", 400, {}
    end
  end)
  self.httpServer:start()
end


function App:_setWndFrame(wnd, frame)
  if not wnd then return end

  local app = hs.axuielement.applicationElement(wnd:application())
  local wasEnhanced = app.AXEnhancedUserInterface
  app.AXEnhancedUserInterface = false

  wnd:setTopLeft(frame.x, frame.y)
  hs.timer.usleep(0.1 * 1000 * 1000)
  local duration = 0
  wnd:setFrame(frame, duration)

  app.AXEnhancedUserInterface = wasEnhanced
end


function App:_moveWndToScreen(wnd, screen)
  ---@type table
  local wndFrame = wnd:frame()
  ---@type table
  local srcFrame = wnd:screen():frame()
  ---@type table
  local dstFrame = screen:frame()

  local dx = (math.abs(srcFrame.x - wndFrame.x)) / srcFrame.w
  local dy = (math.abs(srcFrame.y - wndFrame.y)) / srcFrame.h
  local dw = wndFrame.w / srcFrame.w
  local dh = wndFrame.h / srcFrame.h

  dstFrame.x = dstFrame.x + dstFrame.w * dx
  dstFrame.y = dstFrame.y + dstFrame.h * dy
  dstFrame.w = dstFrame.w * dw
  dstFrame.h = dstFrame.h * dh

  self:_setWndFrame(wnd, dstFrame)
end


function App:_wndClose()
  local delay = 50000
  local wnd = hs.window.frontmostWindow()
  if not wnd then return end
  local app = wnd:application()

  if app:bundleID() == "com.apple.Safari" then
    local menuItem = app:findMenuItem("Close Tab")
    -- Not the last tab?
    if menuItem.enabled then
      -- Close active tab
      app:selectMenuItem("Close Tab")
    else
      local menuItem = app:findMenuItem("Save As...")
      -- Current tab has some page open?
      if menuItem.enabled then
        -- Safari can't close last tab
        app:selectMenuItem("New Tab")
        app:selectMenuItem("Show Previous Tab")
        app:selectMenuItem("Close Tab")
      end
    end
    return
  end

  -- Sometimes "Close Editor" menu item is disabled while there are available
  -- tabs, incorrectly closing VSCode instead of closing tab. Also,
  -- triggering "Close Editor" stops working if VSCode is moved between
  -- desktops.
  if app:bundleID() == "com.microsoft.VSCode" then
    -- ctrl-w to close editor
    hs.eventtap.keyStroke({"⌃"}, "w", delay, app)
    return
  end

  -- Chrome tabs are not exposed via accessibility, and since Chrome 158 the
  -- File menu has no "Close Tab" item, so the generic path below would close
  -- the whole window. Requires Automation permission for Hammerspoon.
  -- Addressed by pid: by name AppleScript may pick another Chrome instance,
  -- e.g. one started by devtools automation.
  if app:bundleID() == "com.google.Chrome" then
    local ok, _, err = hs.osascript.javascript(
      "Application(" .. app:pid() .. ").windows[0].activeTab.close()"
    )
    if not ok then
      hs.alert.show("Can't close Chrome tab: " .. hs.inspect(err))
    end
    return
  end

  -- The whole tab with all its splits, "Close All Panes in Tab". A single
  -- split is closed by m1-s (see karabiner.json).
  if app:bundleID() == "com.googlecode.iterm2" then
    hs.eventtap.keyStroke({"⌥", "⌘"}, "w", delay, app)
    return
  end

  -- Speed optimization to close tabs fast if they are exposed like in
  -- Safari or iTerm2 (searching for app menu items takes some time)
  if wnd:tabCount() > 0 then
    hs.eventtap.keyStroke({"⌘"}, "w", delay, app)
    return
  end

  local menu = app:findMenuItem("Close Editor")
  if menu and menu.enabled then
    app:selectMenuItem("Close Editor")
    return
  end

  local menu = app:findMenuItem("Close Tab")
  if menu and menu.enabled then
    app:selectMenuItem("Close Tab")
    return
  end

  wnd:close()
end


-- A timer nothing holds a reference to is collected before it fires, and
-- whether that happens depends on how much garbage the caller made, so every
-- delayed call is kept here until it runs
local liveTimers = {}
local liveTimerSeq = 0


local function runLater(delay, fn)
  liveTimerSeq = liveTimerSeq + 1
  local id = liveTimerSeq
  liveTimers[id] = hs.timer.doAfter(delay, function()
    liveTimers[id] = nil
    fn()
  end)
end


-- Time given to the app to read the clipboard before it's restored. Pulling
-- an image out of the pasteboard takes an app longer than a bit of text
local CLIP_PASTE_DELAY = 0.1
local CLIP_PASTE_IMAGE_DELAY = 0.5
-- Time given to the app that was focused before a picker to become frontmost
local CLIP_FOCUS_DELAY = 0.2


-- Pastes whatever `write` puts on the clipboard into `app` (the focused app
-- by default) and puts back what was there before. Writing is left to the
-- caller since plain text and named clipboard slots are stored differently
function App:_pasteViaClipboard(write, app)
  -- Not via the frontmost window: apps can refuse accessibility (Slack does
  -- at times), and then the window of some other app is reported instead
  app = app or hs.application.frontmostApplication()
  if not app then return end

  local oldClipboard = hs.pasteboard.uniquePasteboard()
  hs.pasteboard.writeAllData(oldClipboard, hs.pasteboard.readAllData(nil))

  write()
  -- Any change past this one is somebody else copying something
  local ourChange = hs.pasteboard.changeCount()
  local delay = CLIP_PASTE_DELAY
  if hs.pasteboard.typesAvailable().image then
    delay = CLIP_PASTE_IMAGE_DELAY
  end

  -- Not via menu: Telegram's Paste item reports success without pasting.
  -- Keystroke is sent to the app directly to avoid focus issues.
  hs.eventtap.keyStroke({"⌘"}, "v", nil, app)

  runLater(delay, function()
    -- Restoring now would throw away what the user just copied
    if hs.pasteboard.changeCount() == ourChange then
      hs.pasteboard.writeAllData(nil, hs.pasteboard.readAllData(oldClipboard))
    end
    hs.pasteboard.deletePasteboard(oldClipboard)
  end)
end


function App:_paste(text, app)
  self:_pasteViaClipboard(function()
    hs.pasteboard.setContents(text)
  end, app)
end


-- Apps fill the clipboard asynchronously, images take much longer
-- than text, so wait for the change instead of a fixed delay
local CLIP_POLL_STEP = 0.025
local CLIP_COPY_TIMEOUT = 2


function App:_clipCopy(slot)
  local wnd = hs.window.frontmostWindow()
  if not wnd then return end
  local app = wnd:application()

  local oldClipboard = hs.pasteboard.uniquePasteboard()
  hs.pasteboard.writeAllData(oldClipboard, hs.pasteboard.readAllData(nil))
  hs.pasteboard.clearContents()
  local emptyChangeCount = hs.pasteboard.changeCount()

  local function restore()
    hs.pasteboard.writeAllData(nil, hs.pasteboard.readAllData(oldClipboard))
    hs.pasteboard.deletePasteboard(oldClipboard)
  end

  -- command-c may not work due to focus issues
  if not app:selectMenuItem("Copy") then
    hs.eventtap.keyStroke({"⌘"}, "c")
  end

  local deadline = hs.timer.secondsSinceEpoch() + CLIP_COPY_TIMEOUT
  self.clipCopyTimer = hs.timer.doEvery(CLIP_POLL_STEP, function()
    local data = nil
    -- Change count flips exactly when the copied data becomes readable
    if hs.pasteboard.changeCount() ~= emptyChangeCount then
      data = hs.pasteboard.readAllData(nil)
    elseif hs.timer.secondsSinceEpoch() < deadline then
      return
    end

    self.clipCopyTimer:stop()
    if data and next(data) then
      self.clipboards[slot] = data
      hs.alert.show("Copied into clipboard " .. slot)
    else
      hs.alert.show("Nothing to copy")
    end
    restore()
  end)
end


function App:_clipPaste(slot)
  local data = self.clipboards[slot]
  if not data then
    return hs.alert.show("Clipboard " .. slot .. " is empty")
  end

  self:_pasteViaClipboard(function()
    hs.pasteboard.writeAllData(nil, data)
  end)
end


function App:registerMouse()
  local event = {hs.eventtap.event.types.otherMouseDragged}
  self.mouseDragServer = hs.eventtap.new(event, function(e)
    local propDx = hs.eventtap.event.properties["mouseEventDeltaX"]
    local propDy = hs.eventtap.event.properties["mouseEventDeltaY"]
    local dx = e:getProperty(propDx)
    local dy = e:getProperty(propDy)
    -- Prevent mouse move
    hs.mouse.absolutePosition(hs.mouse.absolutePosition())
    local event = {dx, dy}
    local scrollEvent = hs.eventtap.event.newScrollEvent(event, {}, "pixel")
    return true, {scrollEvent}
  end)

  local event = {hs.eventtap.event.types.otherMouseDown}
  self.otherMouseDownServer = hs.eventtap.new(event, function(e)
    local prop = hs.eventtap.event.properties['mouseEventButtonNumber']
    local btn = e:getProperty(prop)
    local mouseButton6 = 5
    if btn ~= mouseButton6 then return end
    self.mouseDragServer:start()
    return true --suppress mouse click
  end)
  self.otherMouseDownServer:start()

  local event = {hs.eventtap.event.types.otherMouseUp}
  self.otherMouseUpServer = hs.eventtap.new(event, function(e)
    local prop = hs.eventtap.event.properties['mouseEventButtonNumber']
    local btn = e:getProperty(prop)
    local mouseButton6 = 5
    if btn ~= mouseButton6 then return end
    self.mouseDragServer:stop()
    return true --suppress mouse click
  end)
  self.otherMouseUpServer:start()
end


function App:icmpPingToHistory(history, msg, ...)
  if msg == "didStart" then
    local address = ...
  elseif msg == "didFail" then
    local error = ...
    print("ping server failed with " .. error)
  elseif msg == "sendPacket" or msg == "sendPacketFailed" then
    local icmp, seq = ...
    local timeSec = hs.timer.absoluteTime() / 1000000000
    table.insert(history, {seq = seq, timeSend = timeSec})
    if #history > self.maxIcmpHistory then
      table.remove(history, 1)
    end
  elseif msg == "receivedPacket" then
    local icmp, seq = ...
    for _, item in ipairs(history) do
      if item.seq == seq then
        local timeSec = hs.timer.absoluteTime() / 1000000000
        item.timeRecv = timeSec
        break
      end
    end
  elseif msg == "receivedUnexpectedPacket" then
    local icmp = ...
    print("received unexpected icmp ")
  end
end


function App:stdOutPingToHistory(history, stdOut)

  local timeRecvSec = hs.timer.absoluteTime() / 1000000000
  local addToHistory = function(item)
    table.insert(history, item)
    if #history > self.maxIcmpHistory then
      table.remove(history, 1)
    end
  end

  -- Request timeout for icmp_seq 460
  local pattern = "Request timeout"
  if stdOut:match(pattern) then
    return addToHistory({error = true})
  end

  -- 64 bytes from 1.1.1.1: icmp_seq=11029 ttl=52 time=34.453 ms
  local pattern = "time=([0-9\\.]+) ms"
  local delayStr = stdOut:match(pattern)
  if not delayStr then
    return addToHistory({error = true})
  end

  local timeSendSec = timeRecvSec - tonumber(delayStr) / 1000
  addToHistory({timeRecv = timeRecvSec, timeSend = timeSendSec})
end


function App:restartInetPingInt()
  if self.inetPingIntSrv then
    self.inetPingIntSrv:stop()
    self.inetPingIntSrv:setCallback(nil)
    self.inetPingIntSrv = nil
  end
  if self.pingInetInt and self.inetIp then
    self.inetPingIntSrv = hs.network.ping.echoRequest(self.inetIp)
    self.inetPingIntSrv:setCallback(function(echoRequestObject, msg, ...)
      self:icmpPingToHistory(self.inetIcmpHistory, msg, ...)
    end)
    self.inetPingIntSrv:start()
  end
end


function App:restartInetPingExt()
  if self.inetPingExtSrv then
    self.inetPingExtSrv:terminate()
    self.inetPingExtSrv:setStreamingCallback(nil)
    self.inetPingExtSrv = nil
  end
  if self.pingInetExt and self.inetIp then
    local app = "/sbin/ping"
    local args = {"-i", "0.2", self.inetIp}
    local streamingCallback = function(task, stdOut, stdErr)
      self:stdOutPingToHistory(self.inetIcmpHistory, stdOut)
      return true
    end
    self.inetPingExtSrv = hs.task.new(app, nil, streamingCallback, args)
    self.inetPingExtSrv:start()
  end
end


function App:restartRouterPingInt()
  if self.routerPingIntSrv then
    self.routerPingIntSrv:stop()
    self.routerPingIntSrv:setCallback(nil)
    self.routerPingIntSrv = nil
  end
  if self.pingRouterInt and self.routerIp then
    self.routerPingIntSrv = hs.network.ping.echoRequest(self.routerIp)
    self.routerPingIntSrv:setCallback(function(echoRequestObject, msg, ...)
      self:icmpPingToHistory(self.routerIcmpHistory, msg, ...)
    end)
    self.routerPingIntSrv:start()
  end
end


function App:restartRouterPingExt()
  if self.routerPingExtSrv then
    self.routerPingExtSrv:terminate()
    self.routerPingExtSrv:setStreamingCallback(nil)
    self.routerPingExtSrv = nil
  end
  if self.pingRouterExt and self.routerIp then
    local app = "/sbin/ping"
    local args = {"-i", "0.2", self.routerIp}
    local streamingCallback = function(task, stdOut, stdErr)
      self:stdOutPingToHistory(self.routerIcmpHistory, stdOut)
      return true
    end
    self.routerPingExtSrv = hs.task.new(app, nil, streamingCallback, args)
    self.routerPingExtSrv:start()
  end
end


function App:netGraphFromIcmpHistory(history)
  local graph = {}
  for i = #history, 1, -1 do
    local item = history[i]
    local graphItem = nil
    if item.timeRecv then
      local ping = item.timeRecv - item.timeSend
      if ping < 0.05 then
        local green = {green = 1}
        local val = (ping / 0.05) * 0.25
        graphItem = {val = val, color = green}
      elseif ping < 0.2 then
        local yellow = {red = 1, green = 1}
        local val = ((ping - 0.05) / (0.20 - 0.05)) * 0.25 + 0.25
        graphItem = {val = val, color = yellow}
      elseif ping < 0.5 then
        local orange = {red = 1, green = 0.5}
        local val = ((ping - 0.20) / (0.50 - 0.20)) * 0.25 + 0.50
        graphItem = {val = val, color = orange}
      elseif ping < 2.0 then
        local red = {red = 1}
        local val = ((ping - 0.50) / (2.00 - 0.50)) * 0.25 + 0.75
        graphItem = {val = val, color = red}
      end
      -- Pings more than 2 seconds are as bad as having no internet
    end
    if not graphItem then
      -- If no reply is received or reply took more than 2 seconds draw gray
      -- columns of different height for visual "in progress" feedback
      local grey = {red = 0.5, green = 0.5, blue = 0.5}
      if (self.heartbeatCounter + i) % 2 == 0 then
        table.insert(graph, {val = 0.2, color = grey})
      else
        table.insert(graph, {val = 0.4, color = grey})
      end
    end
    table.insert(graph, graphItem)
  end
  return graph
end


function App:cpuGraphFromLoadHistory(history)
  local graph = {}
  for i = #history, 1, -1 do
    local load = history[i]
    if load < 0.10 then
      local green = {green = 1}
      local val = (load / 0.10) * 0.25
      table.insert(graph, {val = val, color = green})
    elseif load < 0.20 then
      local yellow = {red = 1, green = 1}
      local val = ((load - 0.10) / (0.20 - 0.10)) * 0.25 + 0.25
      table.insert(graph, {val = val, color = yellow})
    elseif load < 0.50 then
      local orange = {red = 1, green = 0.5}
      local val = ((load - 0.20) / (0.50 - 0.20)) * 0.25 + 0.50
      table.insert(graph, {val = val, color = orange})
    else
      local red = {red = 1}
      local val = ((load - 0.50) / (1.00 - 0.50)) * 0.25 + 0.75
      table.insert(graph, {val = val, color = red})
    end
  end
  return graph
end


function App:getDockItems()
  -- Use exact name since there are "Dock Extra" etc.
  self.dock = hs.application.find("^Dock$")
  if not self.dock then
    return
  end
  -- Dock restart invalidates the cached elements of its items
  local dockPid = self.dock:pid()
  if dockPid ~= self.dockPid then
    self.dockPid = dockPid
    self.tgDock = nil
    self.mimeDock = nil
    self.mailDock = nil
    self.heyDock = nil
    self.slackDock = nil
    self.discordDock = nil
    self.waDock = nil
    self.telemostDock = nil
    self.notionDock = nil
    self.linearDock = nil
    self.itermDock = nil
  end
  local dockElement = hs.axuielement.applicationElement(self.dock)
  -- Nil until accessibility access is granted in system settings
  if not dockElement or not dockElement.AXChildren then
    return
  end
  local firstChild = dockElement.AXChildren[1]
  if firstChild then
    -- Re-read dock items for clicking them
    self.dockItems = firstChild.AXChildren
  end
end


function App:getKarabinerState()
  local dir = "/Library/Application Support/org.pqrs/tmp/"
  local path = dir .. "karabiner_grabber_manipulator_environment.json"
  self.karabinerState = hs.json.read(path)
end


-- Reading an attribute as a field, "item.AXStatusLabel", also fetches the
-- list of all attribute names: several times slower
local function dockBadge(item)
  return item and item:attributeValue("AXStatusLabel")
end


local function dockRunning(item)
  return item and item:attributeValue("AXIsApplicationRunning")
end


function App:onHeartbeat()

  self.heartbeatCounter = self.heartbeatCounter + 1

  -- 0.5% CPU
  if self.pingInetInt then
    if self.inetPingIntSrv and self.inetPingIntSrv:isRunning() then
      self.inetPingIntSrv:sendPayload()
    end
  end
  if self.pingRouterInt then
    if self.routerPingIntSrv and self.routerPingIntSrv:isRunning() then
      self.routerPingIntSrv:sendPayload()
    end
  end

  ----------------------------------------------------------------------------
  -- 0.1% CPU
  -- variable.language.self.lua
  local curCpuUsage = hs.host.cpuUsageTicks()
  local lastCpuActive = self.lastCpuUsage.overall.active
  local activeDiff = curCpuUsage.overall.active - lastCpuActive
  local lastCpuIdle = self.lastCpuUsage.overall.idle
  local idleDiff = curCpuUsage.overall.idle - lastCpuIdle
  self.lastCpuUsage = curCpuUsage
  -- Ticks can stay the same between heartbeats, and the NaN of 0/0 made
  -- the graph drawing throw, which stops the heartbeat timer for good
  if activeDiff + idleDiff > 0 then
    local cpuLoad = activeDiff / (activeDiff + idleDiff)
    table.insert(self.cpuLoadHistory, cpuLoad)
    if #self.cpuLoadHistory > self.maxCpuLoadHistory then
      table.remove(self.cpuLoadHistory, 1)
    end
  end

  -- Updating too often yields high CPU usage
  if self.heartbeatCounter % self.heartbeatsPerSec ~= 0 then
    return
  end

  local heartbeatsToWait = self.heartbeatsInBigTimeout
  local isBigTimeout = (self.heartbeatCounter % heartbeatsToWait) == 0
  isBigTimeout = self.heartbeatCounter == 0 or isBigTimeout

  heartbeatsToWait = self.heartbeatsInMedTimeout
  local isMedTimeout = (self.heartbeatCounter % heartbeatsToWait) == 0
  isMedTimeout = self.heartbeatCounter == 0 or isMedTimeout

  local curTime = hs.timer.absoluteTime() / 1000000000;
  local oneLess = (self.heartbeatsPerSec - 1) * self.heartbeatInterval
  local oneMore = (self.heartbeatsPerSec + 1) * self.heartbeatInterval
  local tooEarly = self.heartbeatTime + oneLess
  local tooLate = self.heartbeatTime + oneMore
  local isOneSecondPassed = false
  -- Around one second passed? (no sleep)
  if curTime >= tooEarly and curTime <= tooLate then
    isOneSecondPassed = true
  end
  self.heartbeatTime = curTime

  local routerGraph = self:netGraphFromIcmpHistory(self.routerIcmpHistory)
  local inetGraph = self:netGraphFromIcmpHistory(self.inetIcmpHistory)
  local cpuGraph = self:cpuGraphFromLoadHistory(self.cpuLoadHistory)

  if isBigTimeout then
    -- Update info about elgato KeyLights
    elgato:update()
    -- Get new dock items to click on them with meta-N hotkeys
    self:getDockItems()
    if self.keepBrightness then
      -- Prevent auto-brightness
      hs.brightness.set(50)
    end

    local lightsCount = elgato:lightsCount()
    if lightsCount ~= self.lastLightsCount then
      self.lastLightsCount = lightsCount
      local title = "Turn on lights (" .. lightsCount .. ")"
      self.menuItem:setSubmenuItemTitle(self.MENU_LIGHTS_ON, title)
      local title = "Turn off lights (" .. lightsCount .. ")"
      self.menuItem:setSubmenuItemTitle(self.MENU_LIGHTS_OFF, title)
    end

    -- check this PC is trusted
    local filename = os.getenv("HOME") .. "/dotfiles/.secure"
    if hs.fs.attributes(filename) ~= nil then
      self.menuItem:setSubmenuItemEnabled(self.MENU_LOAD_PASS, true)
    else
      self.menuItem:setSubmenuItemEnabled(self.MENU_LOAD_PASS, false)
    end
  end

  if isMedTimeout then
    -- TODO: Removed in Karabiner 15.6.0, if I ever need to display this
    -- state I need to write variables to json files in Karabiner script
    -- self:getKarabinerState()
  end

  if not self.tgDock
     or not self.mimeDock
     or not self.mailDock
     or not self.heyDock
     or not self.slackDock
     or not self.discordDock
     or not self.waDock
     or not self.telemostDock
     or not self.notionDock
     or not self.linearDock
     or not self.itermDock then
    -- Do not check too often, CPU expensive
    if isBigTimeout and self.dockItems then
      for _, item in ipairs(self.dockItems) do
        -- Read once: see dockBadge()
        local title = item:attributeValue("AXTitle")
        if title == "Telegram" then
          self.tgDock = item
        end
        if title == "Mimestream" then
          self.mimeDock = item
        end
        if title == "Mail" then
          self.mailDock = item
        end
        if title == "HEY" then
          self.heyDock = item
        end
        if title == "Slack" then
          self.slackDock = item
        end
        if title == "Discord" then
          self.discordDock = item
        end
        if title == "WhatsApp" then
          self.waDock = item
        end
        if title == "Yandex Telemost" then
          self.telemostDock = item
        end
        if title == "Notion" then
          self.notionDock = item
        end
        if title == "Linear" then
          self.linearDock = item
        end
        if title == "iTerm" then
          self.itermDock = item
        end
      end
    end
  end

  -- Reading the interface every second takes 7% of our CPU time, so it is
  -- read on network changes, and on the big timeout in case one is missed
  local ipCheckNeeded = self.ipCheckNeeded or isBigTimeout
  self.ipCheckNeeded = false

  if not self.ipv4IfaceName then
    local ipv4, _ = hs.network.primaryInterfaces()
    if ipv4 then
      self.ipv4IfaceName = ipv4
    end
  end

  if not ipCheckNeeded then
    -- Keeps the last IP
  elseif self.ipv4IfaceName then
    local details = hs.network.interfaceDetails(self.ipv4IfaceName)
    if details then
      local ipv4IfaceDetails = details.IPv4
      if ipv4IfaceDetails then
        local curIp = ipv4IfaceDetails.Addresses[1]
        if self.lastIp ~= curIp then
          self.lastIp = curIp
          -- Mark for recalculation
          self.routerIp = nil
        end
      else
        self.lastIp = nil
      end
    else
      self.lastIp = nil
    end
  else
    self.lastIp = nil
  end

  if not self.lastIp and self.routerIp then
    self.routerIp = nil
    self.routerIcmpHistory = {}
    self:restartRouterPingInt()
    self:restartRouterPingExt()
  end

  local needNewRouterIp = self.lastIp and not self.routerIp
  -- Router Ip can change without local IP being changed on VPN connect
  if (needNewRouterIp or isBigTimeout) and not netstat:isRunning() then
    netstat:get(function(res)
      if not res then
        self.routerIp = nil
        self.routerIcmpHistory = {}
        self:restartRouterPingInt()
        self:restartRouterPingExt()
      elseif self.routerIp ~= res.gateway then
        self.routerIp = res.gateway
        self.routerIcmpHistory = {}
        self:restartRouterPingInt()
        self:restartRouterPingExt()
      end
    end)
  end

  local notifications = {}

  if self.indicateNewMsg then
    if dockBadge(self.tgDock) then
      table.insert(notifications, "T")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.tgDock) then
      table.insert(notifications, "T͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.mimeDock) then
      table.insert(notifications, "E")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.mimeDock) then
      table.insert(notifications, "E͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.mailDock) then
      table.insert(notifications, "e")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.mailDock) then
      table.insert(notifications, "e͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.waDock) then
      table.insert(notifications, "W")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.waDock) then
      table.insert(notifications, "W͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.telemostDock) then
      table.insert(notifications, "y")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.telemostDock) then
      table.insert(notifications, "y͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.slackDock) then
      table.insert(notifications, "S")
    end
  end
  if self.indicateMissedMsgApps then
    if not dockRunning(self.slackDock) then
      table.insert(notifications, "S͓")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.heyDock) then
      table.insert(notifications, "H")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.discordDock) then
      -- "•" indicates channel messages, counter indicates privates and mentions
      if dockBadge(self.discordDock) ~= "•" then
        table.insert(notifications, "D")
      end
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.notionDock) then
      table.insert(notifications, "N")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.linearDock) then
      table.insert(notifications, "L")
    end
  end

  if self.indicateNewMsg then
    if dockBadge(self.itermDock) then
      table.insert(notifications, "t")
    end
  end

  self.menuItem:clear()

  local prefix = {}
  if #notifications > 0 then
    -- Flash notification icons
    if self.heartbeatCounter % 10 == 0 then
      table.insert(prefix, table.concat(notifications, " "))
    else
      table.insert(prefix, (" "):rep(#notifications * 2 - 1))
    end
  end

  local battery = self.battery
  if not self.lastBattery then self.lastBattery = battery end

  -- 100 => 99 discharge takes too much time, assume "fully charged".
  if self.lastBattery == 100 then
    self.batteryDecHistory = {}
  -- "Battery care" stops charing on 80 percent, ignore 80 => 79 "discharge".
  elseif self.lastBattery == 80 then
    -- Do nothing
  else
    if battery > self.lastBattery then
      -- Charge detected, clear history
      self.batteryDecHistory = {}
      self.secondsSinceBatteryDec = 0
    elseif battery == self.lastBattery then
      if isOneSecondPassed then
        self.secondsSinceBatteryDec = self.secondsSinceBatteryDec + 1
      end
    else
      -- Not a discharge jump: overnight stay etc?
      if battery == self.lastBattery - 1 then
        self.batteryDecHistory[self.lastBattery] = self.secondsSinceBatteryDec
      end
      self.secondsSinceBatteryDec = 0
    end
  end
  self.lastBattery = battery

  local recordCount = 0
  local totalTime = 0
  for _, seconds in pairs(self.batteryDecHistory) do
    recordCount = recordCount + 1
    totalTime = totalTime + seconds
  end
  local hrLeft = 0
  local minLeft = 0
  if recordCount > 0 then
    local secPerPercent = totalTime / recordCount
    local secRemaining = battery * secPerPercent
    hrLeft = math.floor(secRemaining / 3600)
    minLeft = math.floor((secRemaining - hrLeft * 3600) / 60)
  end

  local batteryText = ("%.0f"):format(battery)
  if self.showBatteryTime then
    local timeLeft = " ("
    if recordCount > 0 then
      if hrLeft > 0 then
        timeLeft = timeLeft .. hrLeft .. "h"
      end
      if minLeft > 0 then
        if hrLeft > 0 then timeLeft = timeLeft .. " " end
        timeLeft = timeLeft .. minLeft .. "m"
      end
      timeLeft = timeLeft .. ")"
    else
      timeLeft = ""
    end
    batteryText = batteryText .. timeLeft
  end

  -- See getKarabinerState()
  -- self._displayKarabinerIndicator()

  if self.timerEndTime and self.timerEndTime > curTime then
    local diff = self.timerEndTime - curTime
    table.insert(prefix, tostring(math.floor(diff)))
  end
  if #prefix > 0 then
    self.menuItem:setPrefix(table.concat(prefix, " "))
  end

  -- Shown first: an item shown for the first time goes to the left of
  -- the others
  self.menuItem:setGraph(cpuGraph, self.maxCpuLoadHistory)

  if notch:hasNotch() then
    -- The ping graphs and the status are next to the notch
    notch:setGraphs(routerGraph, inetGraph)
    self.menuItem:setNetGraphs(nil, nil)
    self.menuItem:setAttention(nil)
    self.menuItem:setTask(nil)
  else
    self.menuItem:setNetGraphs(routerGraph, inetGraph, self.maxIcmpHistory)
    local attention, task = notch:statusTexts()
    self.menuItem:setAttention(attention)
    self.menuItem:setTask(task)
  end
  -- Negative spacers cut the transparent left margin of the emoji, so
  -- the gap to the item on the left is the same as between other items
  if self.isOnPower then
    self.menuItem:addSpacer(-1)
    self.menuItem:addText("🔌")
  elseif battery <= 20 then
    self.menuItem:addSpacer(-3)
    self.menuItem:addText("🪫")
  else
    self.menuItem:addSpacer(-3)
    self.menuItem:addText("🔋")
  end
  -- Padded to 3 characters of the fixed width font so "1" and "100" take
  -- same space
  self.menuItem:setSuffix(("%-3s"):format(batteryText))
  self.menuItem:update()
  usage:place()
end


function App:_readBattery()
  self.battery = hs.battery.percentage()
  self.isOnPower = hs.battery.isCharging() or hs.battery.isCharged()
end


-- Reading the battery percentage takes ~8 ms, too much for every heartbeat
function App:startNetworkWatcher()
  self.networkWatcher = hs.network.configuration.open()
  self.networkWatcher:monitorKeys({
    "State:/Network/Global/IPv4",
    "State:/Network/Interface/[^/]+/IPv4",
  }, true)
  self.networkWatcher:setCallback(function()
    self.ipCheckNeeded = true
  end)
  self.networkWatcher:start()
end


function App:startBatteryWatcher()
  self:_readBattery()
  self.batteryWatcher = hs.battery.watcher.new(function()
    self:_readBattery()
  end)
  self.batteryWatcher:start()
end


function App:startHeartbeat()
  self.heartbeatTimer = hs.timer.doEvery(self.heartbeatInterval, function()
    self:onHeartbeat()
  end)
end


function App:_displayKarabinerIndicator()
  local indicator = {}
  if self.karabinerState and self.karabinerState["variables"] then
    if self.karabinerState["variables"]["_m1"] == 1 then
      table.insert(indicator, {
        color = {red = 0.0, green = 1.0, blue = 0.0}
      })
    end
    if self.karabinerState["variables"]["_m2"] == 1 then
      table.insert(indicator, {
        color = {red = 1.0, green = 1.0, blue = 0.0}
      })
    end
    if self.karabinerState["variables"]["_m3"] == 1 then
      table.insert(indicator, {
        color = {red = 0.0, green = 1.0, blue = 1.0}
      })
    end
  end
  self.menuItem:addIndicator(indicator)
  self.menuItem:addSpacer(4)
end


function App:_shortenUrl(targetUrl, provider)
  provider = provider or "vk"
  if not self.tinyurlToken or not self.vkToken then
    return hs.alert.show("Passwords not loaded")
  end

  if provider == "vk" then
    local url = "https://api.vk.com/method/utils.getShortLink"
    url = url .. "?" .. "url=" .. hs.http.encodeForQuery(targetUrl)
    url = url .. "&" .. "private=1"
    url = url .. "&" .. "access_token=" .. hs.http.encodeForQuery(self.vkToken)
    url = url .. "&" .. "v=5.199"
    hs.http.asyncPost(url, nil, nil, function(status, response, _)
      if status ~= 200 and status ~= 201 then
        return hs.alert.show("Failed: " .. status)
      end
      local response = hs.json.decode(response)
      if not response.response then
        if response.error then
          dir(response.error)
        else
          dir(response)
        end
        return hs.alert.show("Failed: no data")
      else
        hs.pasteboard.setContents(response.response.short_url)
        return hs.alert.show("Success")
      end
    end)

  elseif provider == "tinyurl" then
    local url = "https://api.tinyurl.com/create"
    local data = hs.json.encode({
      url = targetUrl,
    })
    local headers = {
      ["Content-Type"] = "application/json",
      Authorization = "bearer " .. self.tinyurlToken,
    }
    hs.http.asyncPost(url, data, headers, function(status, response, _)
      if status ~= 200 and status ~= 201 then
        return hs.alert.show("Failed: " .. status)
      end
      local response = hs.json.decode(response)
      if not response.data then
        if response.errors then
          dir(response.errors)
        else
          dir(response)
        end
        return hs.alert.show("Failed: no data")
      else
        hs.pasteboard.setContents(response.data.tiny_url)
        return hs.alert.show("Success")
      end
    end)
  end
end


function App:startTimer(timeoutSec)
  self.timerEndTime = hs.timer.absoluteTime() / 1000000000 + timeoutSec
end


function App:shortenUrlInClipboard()
  local clipboard = hs.pasteboard.readString()
  if not clipboard:match("^https?://") then
    return hs.alert.show("No URL in clipboard")
  end
  if clipboard:match("^https?://tinyurl.com") then
    return hs.alert.show("Short URL in clipboard")
  end
  if clipboard:match("^https?://vk.cc") then
    return hs.alert.show("Short URL in clipboard")
  end
  if clipboard:match("^https?://bit.ly") then
    return hs.alert.show("Short URL in clipboard")
  end
  self:_shortenUrl(clipboard)
end


function App:shortenAndTrimUrlInClipboard()
  local clipboard = hs.pasteboard.readString()
  if not clipboard:match("^https?://") then
    return hs.alert.show("No URL in clipboard")
  end
  if clipboard:match("^https?://tinyurl.com") then
    return hs.alert.show("Short URL in clipboard")
  end
  if clipboard:match("^https?://vk.cc") then
    return hs.alert.show("Short URL in clipboard")
  end
  if clipboard:match("^https?://bit.ly") then
    return hs.alert.show("Short URL in clipboard")
  end
  -- Remove query string before shortening.
  local queryPos = clipboard:find("?")
  if queryPos then
    clipboard = clipboard:sub(1, queryPos - 1)
  end
  self:_shortenUrl(clipboard)
end


function App:tgTypeUsername()
  local app = hs.application.find("Telegram")
  if not app then
    return
  end
  local wnd = app:mainWindow()
  if not wnd then
    return
  end
  local title = wnd:title()
  if not title then
    return
  end

  -- Telegram wraps the window title in invisible bidi control marks
  -- (U+200E, U+2068 etc), strip them or they leak into the pasted name
  local chars = {}
  for _, c in utf8.codes(title) do
    local isBidiMark = c == 0x200E or c == 0x200F
      or (c >= 0x202A and c <= 0x202E)
      or (c >= 0x2066 and c <= 0x2069)
    if not isBidiMark then
      table.insert(chars, utf8.char(c))
    end
  end
  title = table.concat(chars)

  local parts = split(title)
  if #parts <= 0 then
    return
  end

  local name = nil
  if #parts <= 1 then
    name = parts[1]
  else
    local second = parts[2]
    if second:sub(1, 1) == "(" and second:sub(-1) == ")" then
      -- Preferred name can be specified in parenthesis after the name
      name = second:sub(2, -2)
    else
      name = parts[1]
    end
  end

  self:_paste(name)
end


-- Attributes reported for every accessibility tree node, if not empty
local AX_TREE_ATTRS = {
  "AXSubrole", "AXIdentifier", "AXTitle", "AXDescription", "AXValue",
  "AXHelp", "AXPlaceholderValue", "AXRoleDescription",
}
-- Limits so huge trees (like web pages in Chrome) do not hang hammerspoon
local AX_TREE_MAX_NODES = 5000
local AX_TREE_MAX_DEPTH = 30
-- Lists like the telegram chat list can hold thousands of siblings
local AX_TREE_MAX_CHILDREN = 200
local AX_TREE_MAX_VALUE_LEN = 80


-- Cut by utf8 chars, not bytes: a value split in the middle of a multi-byte
-- char makes the whole pasteboard write silently store nothing
local function axTreeTruncate(str)
  if #str <= AX_TREE_MAX_VALUE_LEN then
    return str
  end
  local cut = AX_TREE_MAX_VALUE_LEN + 1
  while cut > 1 and str:byte(cut) & 0xC0 == 0x80 do
    cut = cut - 1
  end
  return str:sub(1, cut - 1) .. "..."
end


function App:_axTreeDump(element, lines, depth, state)
  if state.count >= AX_TREE_MAX_NODES then
    return
  end

  -- Some apps (like Zoom) report an element as its own descendant
  for _, parent in ipairs(state.path) do
    if parent == element then
      lines[#lines + 1] = string.rep("  ", depth) .. "<cycle>"
      return
    end
  end

  state.count = state.count + 1

  local parts = {tostring(element:attributeValue("AXRole") or "?")}

  for _, name in ipairs(AX_TREE_ATTRS) do
    local value = element:attributeValue(name)
    if type(value) == "number" or type(value) == "boolean" then
      value = tostring(value)
    end
    if type(value) == "string" and value ~= "" then
      value = axTreeTruncate(value):gsub("[\r\n]", " ")
      parts[#parts + 1] = name:sub(3) .. '="' .. value .. '"'
    end
  end

  local frame = element:attributeValue("AXFrame")
  if frame then
    parts[#parts + 1] = string.format("frame=%d,%d,%dx%d",
      math.floor(frame.x), math.floor(frame.y),
      math.floor(frame.w), math.floor(frame.h))
  end

  local actions = element:actionNames()
  if actions and #actions > 0 then
    parts[#parts + 1] = "actions=" .. table.concat(actions, ",")
  end

  lines[#lines + 1] = string.rep("  ", depth) .. table.concat(parts, " ")

  if depth >= AX_TREE_MAX_DEPTH then
    return
  end

  local children = element:attributeValue("AXChildren")
  if not children then
    return
  end
  state.path[#state.path + 1] = element
  for i, child in ipairs(children) do
    if i > AX_TREE_MAX_CHILDREN then
      lines[#lines + 1] = string.rep("  ", depth + 1)
        .. "<" .. (#children - AX_TREE_MAX_CHILDREN) .. " more children>"
      break
    end
    self:_axTreeDump(child, lines, depth + 1, state)
  end
  state.path[#state.path] = nil
end


function App:copyAxTree()
  local wnd = hs.window.frontmostWindow()
  if not wnd then
    return hs.alert.show("No focused window")
  end

  local element = hs.axuielement.applicationElement(wnd:application())
  if not element then
    return hs.alert.show("No accessibility element")
  end

  local lines = {}
  local state = {count = 0, path = {}}
  self:_axTreeDump(element, lines, 0, state)

  local text = table.concat(lines, "\n")
  if not utf8.len(text) then
    return hs.alert.show("Broken utf8 in a11y tree")
  end
  hs.pasteboard.setContents(text)
  hs.alert.show("Copied " .. state.count .. " a11y elements")
end


-- Breadth first: the lists we look for are direct window children, so this
-- avoids descending into the huge message list first
function App:_axFind(root, role, title)
  local queue = {root}
  local head = 1
  while head <= #queue do
    local element = queue[head]
    head = head + 1
    if element:attributeValue("AXRole") == role
      and element:attributeValue("AXTitle") == title then
      return element
    end
    local children = element:attributeValue("AXChildren")
    if children then
      for i, child in ipairs(children) do
        if i > AX_TREE_MAX_CHILDREN or #queue >= AX_TREE_MAX_NODES then
          break
        end
        queue[#queue + 1] = child
      end
    end
  end
  return nil
end


-- Telegram has no selection attribute on chat list items, but its window
-- title holds the open chat name wrapped into unicode direction isolates:
-- "<FSI>name<PDI> @ <FSI>account<PDI>"
local function tgOpenChatName(windowTitle)
  return windowTitle:match("\u{2068}(.-)\u{2069}")
end


-- List item titles are comma joined fields, where the name is not always the
-- first one: "name, Seen, <query>, <date>" but "Channel, name, Photo, ..."
-- for channels and groups. Wrapping both sides makes the name match a whole
-- field at any position
local function tgItemIsChat(itemTitle, name)
  local fields = ", " .. itemTitle .. ", "
  return fields:find(", " .. name .. ", ", 1, true) ~= nil
end


-- Item frames cover the whole scrollable list, so only the ones within the
-- window bounds are on the screen
local function tgItemIsVisible(item, wndFrame)
  local frame = item:attributeValue("AXFrame")
  if not frame then
    return false
  end
  local center = frame.y + frame.h / 2
  return center >= wndFrame.y and center <= wndFrame.y + wndFrame.h
end


-- The window title holds the open chat name only, and the same chat may
-- appear in the search results many times, so the name alone can't tell
-- which result is open. Prefer the result we opened last, fall back to the
-- one visible on the screen, since a manually clicked one is always visible
function App:_tgCurrentSearchResult(items, wnd, name)
  local remembered = self.tgSearchIdx and items[self.tgSearchIdx]
  if remembered
    and tostring(remembered:attributeValue("AXTitle") or "") == self.tgSearchTitle
    and tgItemIsChat(self.tgSearchTitle, name)
  then
    return self.tgSearchIdx
  end

  ---@type table
  local wndFrame = wnd:frame()
  local firstMatch = 0
  for i, item in ipairs(items) do
    local title = tostring(item:attributeValue("AXTitle") or "")
    if tgItemIsChat(title, name) then
      if tgItemIsVisible(item, wndFrame) then
        return i
      end
      if firstMatch == 0 then
        firstMatch = i
      end
    end
  end
  return firstMatch
end


-- Returns the search result items, or nil with an error message and a http
-- status code
function App:_tgSearchItems()
  local wnd = hs.window.frontmostWindow()
  if not wnd then
    return nil, "no wnd", 400
  end

  local app = hs.axuielement.applicationElement(wnd:application())
  local list = self:_axFind(app, "AXList", "Chats")
  if not list then
    hs.alert.show("No chat list")
    return nil, "no chat list", 404
  end

  local items = list:attributeValue("AXChildren")
  if not items or #items <= 0 then
    hs.alert.show("No search results")
    return nil, "no search results", 404
  end

  return {app = app, wnd = wnd, items = items}
end


-- Returns the search result items with the index of the open one, zero if
-- none, or nil with an error message and a http status code
function App:_tgSearchState()
  local state, err, code = self:_tgSearchItems()
  if not state then
    return nil, err, code
  end

  -- Without an open chat start from the first result
  state.current = 0
  local name = tgOpenChatName(state.wnd:title() or "")
  if name then
    state.current = self:_tgCurrentSearchResult(state.items, state.wnd, name)
  end

  return state
end


-- Opening is remembered because the window title names the open chat only,
-- which is not enough to tell duplicate results apart
function App:_tgOpenSearchResult(idx, item)
  self.tgSearchIdx = idx
  self.tgSearchTitle = tostring(item:attributeValue("AXTitle") or "")
  item:performAction("AXPress")
end


function App:_tgNoNextSearchResult()
  self.tgSearchIdx = nil
  self.tgSearchTitle = nil
  hs.alert.show("No next search result")
  return "no next search result", 404
end


-- Returns an error message and a http status code, nil if succeeded
function App:tgNextSearchResult()
  local state, err, code = self:_tgSearchState()
  if not state then
    return err, code
  end

  local nextItem = state.items[state.current + 1]
  if not nextItem then
    return self:_tgNoNextSearchResult()
  end

  self:_tgOpenSearchResult(state.current + 1, nextItem)
end


-- Moves to the result after the one that was at `idx`. Looking the open chat
-- up again would not do: dropping it from the folder takes it out of that
-- folder's list, and a chat missing from the list reads as "nothing is open",
-- which sends us back to the very first result. Returns an error message and
-- a http status code, nil if succeeded
function App:_tgNextAfterRemoved(idx, title)
  local state, err, code = self:_tgSearchItems()
  if not state then
    return err, code
  end

  -- A folder list loses the chat, so the next one slides into its index,
  -- while search results keep it and the next one stays behind it
  local atIdx = state.items[idx]
  local removed = not atIdx
    or tostring(atIdx:attributeValue("AXTitle") or "") ~= title
  local nextIdx = removed and idx or idx + 1

  local nextItem = state.items[nextIdx]
  if not nextItem then
    return self:_tgNoNextSearchResult()
  end

  self:_tgOpenSearchResult(nextIdx, nextItem)
end


-- Item of the chat context menu that opens the folder submenu
local TG_ADD_TO_FOLDER = "Add to folder"
-- Menus fade in and out, so every step waits for the one it needs
local TG_MENU_WAIT_SEC = 2.0
local TG_MENU_POLL_SEC = 0.05
-- Qt reacts to the pointer a frame later than the event is posted
local TG_HOVER_SEC = 0.2


-- Telegram draws its menus as borderless windows of their own, siblings of
-- the main window
local function tgMenus(app)
  local res = {}
  for _, child in ipairs(app:attributeValue("AXChildren") or {}) do
    if child:attributeValue("AXRole") == "AXWindow"
      and child:attributeValue("AXSubrole") == "AXDialog" then
      res[#res + 1] = child
    end
  end
  return res
end


-- Without a title returns the first item, which is the first folder for the
-- submenu we are after
local function tgMenuItem(menu, title)
  for _, item in ipairs(menu:attributeValue("AXChildren") or {}) do
    if item:attributeValue("AXRole") == "AXMenuItem"
      and (title == nil or item:attributeValue("AXTitle") == title) then
      return item
    end
  end
  return nil
end


local function tgFindMenuItem(app, title)
  for _, menu in ipairs(tgMenus(app)) do
    local item = tgMenuItem(menu, title)
    if item then
      return item
    end
  end
  return nil
end


-- A submenu shows up as one more menu window, the one without the item we
-- hovered over to open it
local function tgFindSubmenuItem(app, parentTitle)
  for _, menu in ipairs(tgMenus(app)) do
    if not tgMenuItem(menu, parentTitle) then
      local item = tgMenuItem(menu)
      if item then
        return item
      end
    end
  end
  return nil
end


local function tgWaitFor(check, onFound, onTimeout, deadline)
  deadline = deadline or hs.timer.secondsSinceEpoch() + TG_MENU_WAIT_SEC
  local res = check()
  if res then
    return onFound(res)
  end
  if hs.timer.secondsSinceEpoch() >= deadline then
    return onTimeout()
  end
  runLater(TG_MENU_POLL_SEC, function()
    tgWaitFor(check, onFound, onTimeout, deadline)
  end)
end


-- Menu items carry no accessibility actions, so they can only be reached by
-- coordinates. Returns the point the pointer was put at, nil if unknown
local function tgHover(element)
  local frame = element:attributeValue("AXFrame")
  if not frame then
    return nil
  end
  local point = hs.geometry.point(frame.x + frame.w / 2, frame.y + frame.h / 2)
  local moved = hs.eventtap.event.types.mouseMoved
  hs.eventtap.event.newMouseEvent(moved, point):post()
  return point
end


-- Qt ignores a click on a row it does not consider hovered yet, so the click
-- comes as a separate step after the pointer had time to land
local function tgRightClick(element, onDone)
  local point = tgHover(element)
  if not point then
    return false
  end
  runLater(TG_HOVER_SEC, function()
    hs.eventtap.rightClick(point)
    onDone()
  end)
  return true
end


-- Anything closes a menu, a stray click included, and by then its items are
-- remembered coordinates over the chat list, where a click opens whatever
-- chat happens to be there. So the menus are rechecked at the last moment
local function tgClickMenuItem(app, element, onDone, onVanished)
  local point = tgHover(element)
  if not point then
    return onVanished()
  end
  runLater(TG_HOVER_SEC, function()
    if #tgMenus(app) <= 0 then
      return onVanished()
    end
    hs.eventtap.leftClick(point)
    onDone()
  end)
end


-- Drops the open search result from the first folder, which is what clicking
-- an already ticked folder in the submenu does, and moves to the next result
function App:tgRemoveFromFolderAndNext()
  local state, err, code = self:_tgSearchState()
  if not state then
    return err, code
  end

  local item = state.items[state.current]
  if not item then
    hs.alert.show("No current search result")
    return "no current search result", 404
  end
  local itemIdx = state.current
  local itemTitle = tostring(item:attributeValue("AXTitle") or "")

  -- Menus are opened by clicking, and a scrolled out item reports a frame
  -- somewhere off the window, so clicking it would hit whatever is there
  if not tgItemIsVisible(item, state.wnd:frame()) then
    hs.alert.show("Search result is off screen")
    return "search result is off screen", 404
  end

  local mouse = hs.mouse.absolutePosition()
  local function giveUp(msg)
    -- Leave no menu open, else the next hotkey clicks into it
    hs.eventtap.keyStroke({}, "escape")
    hs.mouse.absolutePosition(mouse)
    hs.alert.show(msg)
  end

  local opened = tgRightClick(item, function()
    tgWaitFor(function()
      return tgFindMenuItem(state.app, TG_ADD_TO_FOLDER)
    end, function(addToFolder)
      -- Hovering, not clicking: that is what unfolds the submenu
      tgHover(addToFolder)
      tgWaitFor(function()
        return tgFindSubmenuItem(state.app, TG_ADD_TO_FOLDER)
      end, function(folder)
        tgClickMenuItem(state.app, folder, function()
          -- A menu still on the screen is the frontmost window, and the open
          -- chat name is read off the frontmost window title
          tgWaitFor(function()
            return #tgMenus(state.app) == 0
          end, function()
            hs.mouse.absolutePosition(mouse)
            -- Let the result list settle before looking up the next item
            runLater(TG_HOVER_SEC, function()
              self:_tgNextAfterRemoved(itemIdx, itemTitle)
            end)
          end, function()
            giveUp("Menu stays open")
          end)
        end, function()
          giveUp("Folder menu closed")
        end)
      end, function()
        giveUp("No folder submenu")
      end)
    end, function()
      giveUp("No '" .. TG_ADD_TO_FOLDER .. "' menu item")
    end)
  end)

  if not opened then
    hs.alert.show("No search result frame")
    return "no search result frame", 404
  end
end


-- Native ⇧⌘L is not used since web apps like Google Sheets intercept it.
-- Button title has a hotkey suffix like "Expand Tabs (⇧⌘L)", so match by
-- prefix. Web content is skipped since the button is in the browser UI
function App:chromeToggleTabs()
  local wnd = hs.window.frontmostWindow()
  if not wnd then
    return
  end
  local root = hs.axuielement.windowElement(wnd)
  if not root then
    return
  end

  local NAMES = {"Collapse Tabs", "Expand Tabs"}
  local queue = {root}
  local head = 1
  while head <= #queue do
    local element = queue[head]
    head = head + 1
    local role = element:attributeValue("AXRole")
    if role == "AXButton" then
      local title = tostring(element:attributeValue("AXTitle") or "")
      for _, name in ipairs(NAMES) do
        if title:sub(1, #name) == name then
          element:performAction("AXPress")
          return
        end
      end
    end
    if role ~= "AXWebArea" then
      local children = element:attributeValue("AXChildren")
      if children then
        for i, child in ipairs(children) do
          if i > AX_TREE_MAX_CHILDREN or #queue >= AX_TREE_MAX_NODES then
            break
          end
          queue[#queue + 1] = child
        end
      end
    end
  end
  hs.alert.show("No collapse/expand tabs button")
end


function App:createMenu()

  self.menuItem:addSubmenuItem("Reload", function()
    hs:reload()
  end)
 
  self.menuItem:addSubmenuItem("Load passwords", function()
    local msg = "Enter master password"
    local secure = true
    local _, masterPass = hs.dialog.textPrompt(msg, "", "", "", "", secure)
    if masterPass == "" then
      return
    end
    -- TODO: correctly get home dir

    local db = "/Users/user/dotfiles/auth/passwords.kdbx"
    local app = "/opt/homebrew/bin/keepassxc-cli"

    local args = {
      "show", "-s", db, "tinyurl", "--attributes", "token"
    }

    local onTaskExit = function(exitCode, stdOut, stdErr)
      if exitCode ~= 0 then
        print("keepass stdout")
        print(stdOut)
        print("keepass stderr")
        print(stdErr)
        return hs.alert.show("Error executing keepassxc")
      end
      self.tinyurlToken = stdOut:match("^%s*(.-)%s*$")

      -- TODO: refactor into reusable chain code
      local args = {
        "show", "-s", db, "vk.gvp-url-shortener", "--attributes", "token"
      }
      local onTaskExit = function(exitCode, stdOut, stdErr)
        if exitCode ~= 0 then
          print("keepass stdout")
          print(stdOut)
          print("keepass stderr")
          print(stdErr)
          return hs.alert.show("Error executing keepassxc")
        end
        self.vkToken = stdOut
        hs.alert.show("Loaded")
      end
      local task = hs.task.new(app, onTaskExit, args)
      task:setInput(masterPass)

      -- Do not trust GC
      masterPass = ""
      task:start()
    end

    local task = hs.task.new(app, onTaskExit, args)
    task:setInput(masterPass)
    task:start()
  end, self.MENU_LOAD_PASS)

  self.menuItem:addSubmenuCheckbox(
    "Indicate new messages",
    self.indicateNewMsg,
    function(checked)
      self.indicateNewMsg = checked
      hs.settings.set("indicateNewMsg", self.indicateNewMsg)
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Indicate missed messenger apps",
    self.indicateMissedMsgApps,
    function(checked)
      self.indicateMissedMsgApps = checked
      hs.settings.set("indicateMissedMsgApps", self.indicateMissedMsgApps)
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Ping router (internal)",
    self.pingRouterInt,
    function(checked)
      self.pingRouterInt = checked
      self.routerIcmpHistory = {}
      hs.settings.set("pingRouterInt", self.pingRouterInt)
      self:restartRouterPingInt()
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Ping router (external)",
    self.pingRouterExt,
    function(checked)
      self.pingRouterExt = checked
      self.routerIcmpHistory = {}
      hs.settings.set("pingRouterExt", self.pingRouterExt)
      self:restartRouterPingExt()
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Ping internet (internal)",
    self.pingInetInt,
    function(checked)
      self.pingInetInt = checked
      self.inetIcmpHistory = {}
      hs.settings.set("pingInetInt", self.pingInetInt)
      self:restartInetPingInt()
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Ping internet (external)",
    self.pingInetExt,
    function(checked)
      self.pingInetExt = checked
      self.inetIcmpHistory = {}
      hs.settings.set("pingInetExt", self.pingInetExt)
      self:restartInetPingExt()
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Show battery time",
    self.showBatteryTime,
    function(checked)
      self.showBatteryTime = checked
      hs.settings.set("showBatteryTime", self.showBatteryTime)
    end
  )

  self.menuItem:addSubmenuCheckbox(
    "Keep brightness",
    self.keepBrightness,
    function(checked)
      self.keepBrightness = checked
      hs.settings.set("keepBrightness", self.keepBrightness)
    end
  )

  self.menuItem:addSubmenuSeparator()


  self.menuItem:addSubmenuItem("Timer: 5m", function()
    self:startTimer(5 * 60)
  end)

  self.menuItem:addSubmenuItem("Shorten URL", function()
    self:shortenUrlInClipboard()
  end)

  self.menuItem:addSubmenuItem("Shorten & trim URL", function()
    self:shortenAndTrimUrlInClipboard()
  end)

  self.menuItem:addSubmenuItem("Flatten text", function()
    local str = hs.pasteboard.readString()
    str = str:gsub("^%s*", "")
    str = str:gsub("%s*$", "")
    -- Remove ansi hyphenation
    str = str:gsub("(%w)-%s*\n%s*(%w)", "%1%2")
    -- [] will not work for non-ansi characters like unicode hyphen
    str = str:gsub("(%w)\u{2010}%s*\n%s*(%w)", "%1%2")
    str = str:gsub("\n", " ")
    str = str:gsub("%s+", " ") -- Collapse two+ spaces into one
    hs.pasteboard.setContents(str)
  end)

  self.menuItem:addSubmenuItem("Turn on lights", function()
    elgato:switch(true)
  end, self.MENU_LIGHTS_ON)

  self.menuItem:addSubmenuItem("Turn off lights", function()
    elgato:switch(false)
  end, self.MENU_LIGHTS_OFF)

  self.menuItem:addSubmenuItem("Enable Karabiner", function()
    local appDir = "/Library/Application Support/org.pqrs/Karabiner-Elements"
    local appBin = appDir .. "/bin/karabiner_cli"
    local args = {"--select-profile", "main"}
    local task = hs.task.new(appBin, function() end, args)
    task:start()
  end)

  self.menuItem:addSubmenuItem("Disable Karabiner", function()
    local appDir = "/Library/Application Support/org.pqrs/Karabiner-Elements"
    local appBin = appDir .. "/bin/karabiner_cli"
    local args = {"--select-profile", "empty"}
    local task = hs.task.new(appBin, function() end, args)
    task:start()
  end)

  self.menuItem:addSubmenuItem("Toggle Dock", function()
    hs.eventtap.keyStroke({"option", "cmd"}, "d")
  end)
end

function App:_createSymbolPicker()
  local choices = {}
  for _, pair in pairs(self.symbols) do
    local symbol = pair[1]
    local name = pair[2]
    table.insert(choices, {
      text = symbol .. " " .. name,
      symbol = symbol
    })
  end

  local function onConfirm()
    local chooser = self.symbolPicker
    if chooser:isVisible() then
      chooser:select(chooser:selectedRow())
    end
  end

  local function onSelect(choice)
    for _, hotkey in ipairs(self.symbolPickerHotkeys) do
      hotkey:disable()
    end
    -- hs.window.filter sometimes loses track of an app's windows, so its
    -- focus history can't be trusted to know where the picker was opened
    local window = self.symbolPickerOldWindow
    local app = self.symbolPickerOldApp
    self.symbolPickerOldWindow = nil
    self.symbolPickerOldApp = nil
    if window then
      window:focus()
    elseif app then
      -- No window if the app refuses accessibility, the filter's focus
      -- history won't have it either and would focus some other app
      app:activate()
    else
      focusLastFocused()
    end

    hs.keycodes.setLayout(self.symbolPickerOldLayout)
    if not choice then
      return
    end

    -- Focus comes back asynchronously, so the paste waits for the chooser to
    -- be out of the way
    runLater(CLIP_FOCUS_DELAY, function()
      self:_paste(choice["symbol"], app)
    end)
  end

  self.symbolPickerHotkeys = {
    hs.hotkey.new({}, "return", onConfirm),
    hs.hotkey.new({"cmd"}, "return", onConfirm),
    hs.hotkey.new({"shift"}, "return", onConfirm),
  }

  self.symbolPicker = hs.chooser.new(onSelect)
  self.symbolPicker:choices(choices)
end


-- Choosers are never freed, so a new one per call leaks a window and a
-- run loop observer that costs CPU on every run loop iteration
function App:showSymbolPicker()
  if not self.symbolPicker then
    self:_createSymbolPicker()
  end

  if not self.symbolPicker:isVisible() then
    self.symbolPickerOldWindow = hs.window.focusedWindow()
    self.symbolPickerOldApp = hs.application.frontmostApplication()
    self.symbolPickerOldLayout = hs.keycodes.currentLayout()
  end
  hs.keycodes.setLayout("ABC")

  for _, hotkey in ipairs(self.symbolPickerHotkeys) do
    hotkey:enable()
  end

  self.symbolPicker:query("")
  self.symbolPicker:show()
end
