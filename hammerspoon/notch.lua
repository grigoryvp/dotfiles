-- Two "ears" at the sides of the notch, see specs/notch.spec.md. Left:
-- the ping to the router and what needs attention: the time of a running
-- observability task or the notifications. Right: the latest task's state icon
-- and the ping to the internet.
notch = {
  -- {screen, left, right, height} for each screen with a notch
  _notches = {},
  -- {left, right} canvas pairs, one for each notch
  _ears = {},
  -- Sides narrowed to a strip, since the active app's menus reach there
  _narrow = {left = false, right = false},
  -- The "_narrow" of each app by bundle ID: menus change with the app only
  _narrowByApp = {},
  -- Number of ping graph columns
  _graphLen = 0,
  _earWidth = 0,
  _timer = nil,
  -- Gets whether the left ear was clicked and the point under the notch
  _onClick = nil,
  _screenWatcher = nil,
  _appWatcher = nil,
  -- See screensKey()
  _screensKey = nil,
  -- notchesScript results by screensKey()
  _notchesJsonByScreens = {},
}

-- An ear extends this far under the notch: its inner corners are hidden
-- there, so it merges with the notch.
local underNotch = 10
-- Matches the notch's own bottom corners
local cornerRadius = 8
-- Keeps the notch shape while the app menus need the room
local narrowWidth = cornerRadius
-- Fits "59m" in the font below
local textWidth = 24
-- Keeps the graph off the rounded corner
local outerPad = 6
local gap = 4
local graphHeight = 20
local icons = {running = "⌛", success = "✅", error = "⚠️"}
local notificationIcon = "🔔"
local resultExpirySec = 10 * 60
-- Seconds, then minutes, hours and days, so the time fits the ear
local timerUnits = {
  {size = 60, suffix = "m", limit = 60 * 60},
  {size = 60 * 60, suffix = "h", limit = 24 * 60 * 60},
  {size = 24 * 60 * 60, suffix = "d", limit = math.huge},
}

-- Hammerspoon has no API for the notch: the menu bar areas at its sides
-- are only in NSScreen.
local notchesScript = [[
ObjC.import("AppKit");
const result = [];
const screens = $.NSScreen.screens;
for (let i = 0; i < screens.count; i++) {
  const screen = screens.objectAtIndex(i);
  const left = screen.auxiliaryTopLeftArea;
  const right = screen.auxiliaryTopRightArea;
  if (left.size.width > 0 && right.size.width > 0) {
    result.push({
      x: screen.frame.origin.x,
      left: left.origin.x + left.size.width,
      right: right.origin.x,
      height: left.size.height,
    });
  }
}
JSON.stringify(result);
]]


-- macOS reports screen changes far more often than the screens change:
-- dozens per second while the emoji picker is used.
local function screensKey()
  local parts = {}
  for _, screen in ipairs(hs.screen.allScreens()) do
    table.insert(parts, screen:getUUID() .. screen:fullFrame().string)
  end
  return table.concat(parts, ";")
end


function notch:_findNotches()
  self._notches = {}
  local key = screensKey()
  -- Each JXA call leaks its JavaScript VM with the whole AppKit bridge,
  -- megabytes, so it runs once per screen layout.
  local json = self._notchesJsonByScreens[key]
  if not json then
    local ok
    ok, json = hs.osascript.javascript(notchesScript)
    if not ok then
      print("ERROR: failed to get the notch geometry")
      return
    end
    self._notchesJsonByScreens[key] = json
  end
  self._screensKey = key
  for _, area in ipairs(hs.json.decode(json)) do
    for _, screen in ipairs(hs.screen.allScreens()) do
      -- NSScreen and hs.screen share the x axis, but not the y one
      if screen:fullFrame().x == area.x then
        table.insert(self._notches, {
          screen = screen,
          left = area.left,
          right = area.right,
          height = area.height,
        })
      end
    end
  end
end


-- X of the text and of the graph in an ear canvas. The text is next to the
-- notch: there is no status most of the time, and the empty part then
-- looks like the notch itself.
function notch:_layout(isLeft)
  local graphWidth = self._earWidth - outerPad - textWidth - gap * 2
  if isLeft then
    return outerPad + graphWidth + gap, outerPad
  end
  return underNotch + gap, underNotch + gap + textWidth + gap
end


-- Elements: 1 is the background, 2 the text, the rest the graph
function notch:_newEar(frame, isLeft, area)
  local canvas = hs.canvas.new(frame)
  -- macOS moves a window of a lower level down out of the menu bar
  canvas:level(hs.canvas.windowLevels.mainMenu + 1)
  canvas:behavior({"canJoinAllSpaces", "stationary"})
  -- Sticks out of the canvas at the top and on the notch side, so only the
  -- outer bottom corner is rounded
  canvas:appendElements({
    type = "rectangle",
    action = "fill",
    fillColor = {red = 0, green = 0, blue = 0},
    roundedRectRadii = {xRadius = cornerRadius, yRadius = cornerRadius},
    frame = {
      x = isLeft and 0 or -cornerRadius,
      y = -cornerRadius,
      w = frame.w + cornerRadius,
      h = frame.h + cornerRadius,
    },
  })
  local textX = self:_layout(isLeft)
  canvas:appendElements({
    type = "text",
    text = "",
    frame = {x = textX, y = 8, w = textWidth, h = frame.h},
  })
  canvas:canvasMouseEvents(true)
  canvas:mouseCallback(function(_, message)
    if message == "mouseDown" and self._onClick then
      self._onClick(isLeft, {
        x = (area.left + area.right) / 2,
        y = area.screen:fullFrame().y + area.height,
        screen = area.screen,
      })
    end
  end)
  menuitem.showUnlessFullscreen(canvas)
  return canvas
end


function notch:_deleteEars()
  for _, pair in ipairs(self._ears) do
    pair.left:delete()
    pair.right:delete()
  end
  self._ears = {}
end


function notch:_createEars()
  local leftWidth = self._narrow.left and narrowWidth or self._earWidth
  local rightWidth = self._narrow.right and narrowWidth or self._earWidth
  for _, area in ipairs(self._notches) do
    local y = area.screen:fullFrame().y
    table.insert(self._ears, {
      left = self:_newEar({
        x = area.left - leftWidth,
        y = y,
        w = leftWidth + underNotch,
        h = area.height,
      }, true, area),
      right = self:_newEar({
        x = area.right - underNotch,
        y = y,
        w = rightWidth + underNotch,
        h = area.height,
      }, false, area),
      height = area.height,
      -- See menuitem.updateGraph(): the background and the text go first
      leftDrawn = {base = 2, count = 2},
      rightDrawn = {base = 2, count = 2},
    })
  end
end


-- Which ears the menu bar items of the app overlap. The app menus fill the
-- menu bar from the left, and macOS moves those that don't fit to the right
-- of the notch, but doesn't know about the ears.
function notch:_menuOverlap(app)
  local result = {left = false, right = false}
  local appElement = hs.axuielement.applicationElement(app)
  local menuBar = appElement and appElement:attributeValue("AXMenuBar")
  if not menuBar then return result end
  for _, item in ipairs(menuBar:attributeValue("AXChildren") or {}) do
    local f = item:attributeValue("AXFrame")
    for _, area in ipairs(self._notches) do
      local top = area.screen:fullFrame().y
      if f and f.y < top + area.height then
        local right = f.x + f.w
        if f.x < area.left and right > area.left - self._earWidth then
          result.left = true
        end
        if right > area.right and f.x < area.right + self._earWidth then
          result.right = true
        end
      end
    end
  end
  return result
end


-- Checked on app activation instead of polling: an app rarely changes its
-- menus while active, and the result is cached by app.
function notch:_checkMenus(app)
  if not app then return end
  local bundleID = app:bundleID()
  local narrow = bundleID and self._narrowByApp[bundleID]
  if not narrow then
    narrow = self:_menuOverlap(app)
    if bundleID then
      self._narrowByApp[bundleID] = narrow
    end
  end
  local same = narrow.left == self._narrow.left
    and narrow.right == self._narrow.right
  if same then return end
  self._narrow = narrow
  self:_deleteEars()
  self:_render()
end


-- The text and the seconds until it changes
local function timerText(age)
  if age < 60 then
    return tostring(math.floor(age)), 1 - age % 1
  end
  for _, unit in ipairs(timerUnits) do
    if age < unit.limit then
      return math.floor(age / unit.size) .. unit.suffix,
        unit.size - age % unit.size
    end
  end
end


-- The time of the latest running task, so a ticking timer means that
-- something runs, else the notifications icon. Also returns the seconds
-- until it changes, nil if it doesn't.
function notch:_attention(now)
  local task = observability:latestTask(true)
  if task then
    return timerText(now - task.start_sec)
  end
  if observability:hasNotifications() then
    return notificationIcon
  end
  return nil
end


-- The latest task's state icon and the seconds until it expires
function notch:_taskIcon(now)
  local task = observability:latestTask()
  if not task then return nil end
  if task.state == "running" then
    return icons.running
  end
  local left = task.finish_sec + resultExpirySec - now
  if left <= 0 then return nil end
  return icons[task.state], left
end


local function styled(text)
  return hs.styledtext.new(text, {
    font = {name = "Menlo", size = 12},
    color = {white = 1},
    paragraphStyle = {alignment = "center"},
  })
end


-- Sleeps until the texts change instead of ticking, to save battery
function notch:_render()
  if self._timer then
    self._timer:stop()
    self._timer = nil
  end
  local now = hs.timer.secondsSinceEpoch()
  local attention, attentionWait = self:_attention(now)
  local icon, iconWait = self:_taskIcon(now)
  if #self._ears == 0 then
    self:_createEars()
  end
  -- Idle ears stay, empty, as do narrowed ones
  if self._narrow.left then attention = nil end
  if self._narrow.right then icon = nil end
  for _, pair in ipairs(self._ears) do
    pair.left[2].text = styled(attention or "")
    pair.right[2].text = styled(icon or "")
  end
  local wait = math.min(attentionWait or math.huge, iconWait or math.huge)
  if wait < math.huge then
    self._timer = hs.timer.doAfter(wait, function()
      self:_render()
    end)
  end
end


-- Called on every heartbeat with menuitem graphs
function notch:setGraphs(routerGraph, inetGraph)
  local _, leftGraphX = self:_layout(true)
  local _, rightGraphX = self:_layout(false)
  for _, pair in ipairs(self._ears) do
    menuitem.showUnlessFullscreen(pair.left)
    menuitem.showUnlessFullscreen(pair.right)
    local y = (pair.height - graphHeight) / 2
    if not self._narrow.left then
      menuitem.updateGraph(pair.left, pair.leftDrawn, routerGraph,
        self._graphLen, leftGraphX, y, graphHeight)
    end
    if not self._narrow.right then
      menuitem.updateGraph(pair.right, pair.rightDrawn, inetGraph,
        self._graphLen, rightGraphX, y, graphHeight)
    end
  end
end


-- Without one the graphs and the status go to the menu bar
function notch:hasNotch()
  return #self._notches > 0
end


-- The texts of the left and the right ear, nil while idle
function notch:statusTexts()
  local now = hs.timer.secondsSinceEpoch()
  return (self:_attention(now)), (self:_taskIcon(now))
end


function notch:setClickCallback(fn)
  self._onClick = fn
end


-- "graphLen" is the number of ping graph columns
function notch:start(graphLen)
  self._graphLen = graphLen
  local graphWidth = graphLen * 2 + 2
  self._earWidth = outerPad + textWidth + gap + graphWidth + gap
  self:_findNotches()
  self:_render()
  observability:onChange(function(kind)
    if kind ~= "log" then self:_render() end
  end)
  self:_checkMenus(hs.application.frontmostApplication())
  self._screenWatcher = hs.screen.watcher.new(function()
    if screensKey() == self._screensKey then return end
    self:_deleteEars()
    self:_findNotches()
    -- The overlaps depend on the notch position
    self._narrowByApp = {}
    self:_render()
    self:_checkMenus(hs.application.frontmostApplication())
  end)
  self._screenWatcher:start()
  self._appWatcher = hs.application.watcher.new(function(_, event, app)
    if event == hs.application.watcher.activated then
      self:_checkMenus(app)
    end
  end)
  self._appWatcher:start()
end
