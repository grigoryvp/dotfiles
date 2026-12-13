-- Tests of Telegram helpers, run by hammerspoon/test.lua after its own.

-- Window title of a Telegram chat, with names wrapped into U+2068 U+2069
local function tgTitle(name)
  return "\u{2068}" .. name .. "\u{2069} @ \u{2068}me\u{2069}"
end


local function typedUsername(title)
  local app = App:new()
  local pasted = nil
  app._paste = function(_, text) pasted = text end
  replaceHs(hs.application, "find", function()
    return {mainWindow = function()
      return {title = function() return title end}
    end}
  end)
  app:tgTypeUsername()
  restoreHs()
  return pasted
end


assert(typedUsername(tgTitle("Bob")) == "Bob")
assert(typedUsername(tgTitle("John (Johnny) Smith")) == "Johnny")
assert(typedUsername(tgTitle("John Smith")) == "John")
assert(typedUsername("") == nil)


local function ax(attrs, children)
  local element = {attrs = attrs, pressed = 0}
  attrs.AXChildren = children
  function element:attributeValue(name) return self.attrs[name] end
  function element:performAction(name)
    if name == "AXPress" then self.pressed = self.pressed + 1 end
  end
  return element
end


-- Frontmost window (mock frame 0,0,100x100) with the chat list rows titled
-- `titles`, 20pt high from the top unless `frames` overrides them. Without
-- `open` no chat is open. Returns the rows
local function chatList(titles, open, frames)
  local rows = {}
  for i, title in ipairs(titles) do
    local frame = frames and frames[i]
      or {x = 0, y = (i - 1) * 20, w = 100, h = 20}
    rows[i] = ax({AXRole = "AXRow", AXTitle = title, AXFrame = frame})
  end
  local list = ax({AXRole = "AXList", AXTitle = "Chats"}, rows)
  local root = ax({AXRole = "AXApplication"}, {
    ax({AXRole = "AXWindow"}, {list})
  })
  local wnd = HsWindow:new()
  function wnd:title() return open and tgTitle(open) or "Telegram" end
  replaceHs(hs, "alert", {show = function() end})
  replaceHs(hs.axuielement, "applicationElement", function() return root end)
  replaceHs(hs.window, "frontmostWindow", function() return wnd end)
  return rows
end


-- Index of the only row pressed once, nil if none
local function pressedRow(rows)
  local pressed = nil
  for i, row in ipairs(rows) do
    if row.pressed > 0 then
      assert(pressed == nil and row.pressed == 1)
      pressed = i
    end
  end
  return pressed
end


-- Returns the pressed row and what tgNextSearchResult() returned
local function openNext(app, titles, open, frames)
  local rows = chatList(titles, open, frames)
  local err, code = app:tgNextSearchResult()
  restoreHs()
  return pressedRow(rows), err, code
end


local app = App:new()
assert(openNext(app, {"Ann, Seen", "Bob"}) == 1)
assert(app.tgSearchIdx == 1 and app.tgSearchTitle == "Ann, Seen")
-- The name matches a whole field, not a prefix, at any position
assert(openNext(App:new(), {"Bobby, Seen", "Bob, Seen", "Cat"}, "Bob") == 3)
assert(openNext(App:new(), {"Channel, Bob, Photo", "Cat"}, "Bob") == 2)

local duplicates = {"Bob, a", "X", "Bob, b", "Y"}
local offScreen = {{x = 0, y = -200, w = 100, h = 20}}
assert(openNext(App:new(), duplicates, "Bob", offScreen) == 4)
app = App:new()
app.tgSearchIdx, app.tgSearchTitle = 3, "Bob, b"
assert(openNext(app, duplicates, "Bob") == 4)
app.tgSearchIdx, app.tgSearchTitle = 3, "Bob, old"
assert(openNext(app, duplicates, "Bob") == 2)

app = App:new()
app.tgSearchIdx, app.tgSearchTitle = 2, "Bob"
local row, err, code = openNext(app, {"Ann", "Bob"}, "Bob")
assert(row == nil and err == "no next search result" and code == 404)
assert(app.tgSearchIdx == nil and app.tgSearchTitle == nil)
row, err, code = openNext(App:new(), {}, "Bob")
assert(err == "no search results" and code == 404)


local function openAfterRemoved(app, titles)
  local rows = chatList(titles)
  local err, code = app:_tgNextAfterRemoved(2, "Bob")
  restoreHs()
  return pressedRow(rows), err, code
end


-- A folder list loses the removed chat, search results keep it
app = App:new()
assert(openAfterRemoved(app, {"Ann", "Cat", "Dan"}) == 2)
assert(app.tgSearchIdx == 2 and app.tgSearchTitle == "Cat")
assert(openAfterRemoved(App:new(), {"Ann", "Bob", "Cat"}) == 3)
row, err, code = openAfterRemoved(App:new(), {"Ann"})
assert(row == nil and code == 404)
