-- The harness window under the notch (harness.html), see
-- specs/harness.spec.md.
harnessui = {
  _view = nil,
  _tab = "notifications",
  _hiddenSec = 0,
}

local width = 480
local height = 420
-- A click on an ear first takes the focus from the window, which hides it;
-- that click must not show the window back.
local refocusSec = 0.3


function harnessui:start(srcDir)
  local file = io.open(srcDir .. "harness.html")
  if not file then
    return print("ERROR: harnessui can't read harness.html")
  end
  local html = file:read("a")
  file:close()
  local ucc = hs.webview.usercontent.new("harness")
  ucc:setCallback(function(message)
    self:_onMessage(message.body)
  end)
  local view = hs.webview.new({x = 0, y = 0, w = width, h = height}, {}, ucc)
  view:windowStyle({"borderless", "closable"})
  view:transparent(true)
  view:shadow(true)
  view:allowTextEntry(true)
  view:closeOnEscape(true)
  -- Escape hides it instead
  view:deleteOnClose(false)
  view:level(hs.drawing.windowLevels.popUpMenu)
  view:behaviorAsLabels({"canJoinAllSpaces"})
  view:windowCallback(function(action, _, hasFocus)
    if action == "closing" or (action == "focusChange" and not hasFocus) then
      self:_hide()
    end
  end)
  view:html(html)
  self._view = view
  harness:onChange(function()
    if self._view:isVisible() then self:_render() end
  end)
end


function harnessui:_render()
  local state = harness:state()
  state.now = hs.timer.secondsSinceEpoch()
  self._view:evaluateJavaScript("render(" .. hs.json.encode(state) .. ")")
end


function harnessui:_showTab(tab)
  self._tab = tab
  self._view:evaluateJavaScript("showTab('" .. tab .. "')")
end


function harnessui:_hide()
  if not self._view:isVisible() then return end
  self._view:hide()
  self._hiddenSec = hs.timer.secondsSinceEpoch()
end


function harnessui:_openConsole()
  self:_hide()
  local iterm = hs.application.get("iTerm2")
  if not iterm then return end
  iterm:activate()
  iterm:selectMenuItem({"Scripts", "Manage", "Console"})
end


function harnessui:_onMessage(body)
  if body.action == "tab" then
    self._tab = body.tab
  elseif body.action == "console" then
    self:_openConsole()
  elseif body.action == "delete" then
    if body.kind == "task" then
      harness:deleteTask(body.id)
    elseif body.kind == "notification" then
      harness:deleteNotification(body.id)
    end
  elseif body.action == "clear" then
    if body.kind == "tasks" then
      harness:clearTasks()
    elseif body.kind == "notifications" then
      harness:clearNotifications()
    elseif body.kind == "log" then
      harness:clearLog()
    end
  end
end


-- "anchor" is {x, y, screen}: the window is centered under the point. A
-- click on the ear of the open tab closes the window, on the other ear
-- switches the tab.
function harnessui:toggle(tab, anchor)
  if not self._view then return end
  if self._view:isVisible() then
    if tab == self._tab then return self:_hide() end
    return self:_showTab(tab)
  end
  local sinceHidden = hs.timer.secondsSinceEpoch() - self._hiddenSec
  if tab == self._tab and sinceHidden < refocusSec then return end
  local f = anchor.screen:fullFrame()
  local x = math.max(f.x, math.min(anchor.x - width / 2, f.x + f.w - width))
  self._view:frame({x = x, y = anchor.y, w = width, h = height})
  self:_render()
  self:_showTab(tab)
  -- A window of a background app doesn't get the keyboard, so Escape and
  -- the focus loss wouldn't work.
  hs.focus()
  self._view:show()
  self._view:hswindow():focus()
end
