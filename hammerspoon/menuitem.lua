menuitem = {}
-- Virtual pixels, fills retune by scaling to 48. One pixel less is not
-- a complete fit, while one pixel more cuts top and bottom parts.
local menuHeight = 24
-- Font height that approximately resembles default menubar font
local fontHeight = 13
-- Offset, in virtual pixels, from menubar top. Given menuHeight and
-- fontHeight this provides font position that resembles default one.
local fontTopOffset = 3
--- Maximum number of text objects cached
local maxCacheSize = 100
-- Same font as the drawn text. Without a color macOS picks the one it uses
-- for the menu bar, which follows the wallpaper and not the system theme.
local titleFont = {name = "Courier", size = fontHeight}


-- Elements of a ping or load graph with its top left corner at x, y, and
-- its width. The notch ears draw graphs too.
function menuitem.graphElements(graph_data, max_len, x, y, height)
  local width = max_len * 2 + 2
  local elements = {
    {
      type = "rectangle",
      frame = {x = x, y = y, w = width, h = height},
      fillColor = {red = 0, green = 0, blue = 0},
      action = "fill"
    },
    {
      type = "rectangle",
      frame = {x = x, y = y, w = width, h = height},
      strokeColor = {red = 0.5, green = 0.5, blue = 0.5},
      action = "stroke"
    },
  }
  for i = 1, #graph_data do
    local item = graph_data[i]
    local barHeight = item.val * (height - 2)
    if barHeight < 2 then barHeight = 2 end
    if barHeight > height - 2 then barHeight = height - 2 end
    table.insert(elements, {
      type = "rectangle",
      frame = {
        x = x + 1 + (i - 1) * 2,
        y = y + height - 1 - barHeight,
        w = 2,
        h = barHeight
      },
      fillColor = item.color,
      action = "fill"
    })
  end
  return elements, width
end


-- Changes the graph elements of the canvas in place, and only those that
-- changed: recreating them every second took a fifth of our CPU time.
-- "drawn" keeps what each element shows by index, the number of elements
-- in "count", and in "base" the number of the other elements before the
-- graph.
function menuitem.updateGraph(canvas, drawn, graph_data, max_len, x, y,
                              height)
  local elements = menuitem.graphElements(graph_data, max_len, x, y, height)
  for i, element in ipairs(elements) do
    local index = drawn.base + i
    local f = element.frame
    local color = element.fillColor or element.strokeColor
    local key = string.format("%g %g %g %g %s %s %s %s",
      f.x, f.y, f.w, f.h, color.red, color.green, color.blue, color.alpha)
    if index > drawn.count then
      canvas:appendElements(element)
      drawn.count = index
    elseif drawn[index] ~= key then
      canvas[index].frame = f
      canvas[index].fillColor = element.fillColor
    end
    drawn[index] = key
  end
  -- The history is shorter right after a start
  while drawn.count > drawn.base + #elements do
    canvas[drawn.count] = nil
    drawn[drawn.count] = nil
    drawn.count = drawn.count - 1
  end
end


-- The hs.spaces calls take ~0.4 ms per canvas, so their results are shared
-- by the canvases of one menu update, and a space keeps its type
local spacesTtlNs = 0.5 * 1e9
local spacesTime = nil
local spaceTypes = {}
-- By screen UUID
local fullscreenScreens = {}


local function updateFullscreenScreens()
  local now = hs.timer.absoluteTime()
  if spacesTime and now - spacesTime < spacesTtlNs then return end
  spacesTime = now
  -- Only the active spaces are kept, so closed ones don't pile up
  local types = {}
  fullscreenScreens = {}
  for uuid, space in pairs(hs.spaces.activeSpaces() or {}) do
    types[space] = spaceTypes[space] or hs.spaces.spaceType(space)
    fullscreenScreens[uuid] = types[space] == "fullscreen"
  end
  spaceTypes = types
end


-- Our canvases join fullscreen spaces too, despite no fullscreen auxiliary
-- behavior, and there stay over a fullscreen video. Checked every second
-- with the menu update.
function menuitem.onFullscreenSpace(frame)
  updateFullscreenScreens()
  local center = hs.geometry.rect(frame).center
  for _, screen in ipairs(hs.screen.allScreens()) do
    if center:inside(screen:fullFrame()) then
      return fullscreenScreens[screen:getUUID()] == true
    end
  end
  return false
end


-- Hidden on a fullscreen space, see menuitem.onFullscreenSpace()
function menuitem.showUnlessFullscreen(canvas)
  local shown = not menuitem.onFullscreenSpace(canvas:frame())
  if shown ~= canvas:isShowing() then
    if shown then canvas:show() else canvas:hide() end
  end
end


-- Shows a GraphItem or TextItem. Created on the first show, not on start:
-- macOS puts a shown back item where it was removed, and the items hidden
-- at start came back in a wrong order once the graphs got wider.
-- returnToMenuBar() creates the item anew: with a default name, and with
-- the menu but without the click callback.
local function showItem(inst)
  if not inst._item then
    -- macOS keeps the places of the items by their autosave names, and
    -- the default names are by the count of the items, so a name is given
    inst._item = hs.menubar.new(true, inst._name)
    if inst._menu then inst._item:setMenu(inst._menu) end
  else
    inst._item:returnToMenuBar()
    inst._item:autosaveName(inst._name)
  end
  if inst._onClick then inst._item:setClickCallback(inst._onClick) end
end


local function setItemMenu(inst, menu)
  inst._menu = menu
  if inst._item then inst._item:setMenu(menu) end
end


-- An item whose icon is a transparent placeholder: the graph is drawn over
-- it by a canvas whose bars change in place, while a new icon every second
-- took half of our CPU time.
local GraphItem = {}
GraphItem.__index = GraphItem


-- Hidden until the first graph: an empty item still takes space
function GraphItem.new(name)
  return setmetatable({
    -- See showItem()
    _item = nil,
    _name = name,
    _graph = nil,
    _canvas = nil,
    -- See menuitem.updateGraph()
    _drawn = {base = 0, count = 0},
  }, GraphItem)
end


-- nil hides the item. Hidden and shown back, an item keeps its place.
function GraphItem:set(graph_data, max_len)
  if not graph_data then
    if self._graph then
      self._item:removeFromMenuBar()
      if self._canvas then self._canvas:hide() end
      self._graph = nil
    end
    return
  end
  if not self._graph then
    showItem(self)
  end
  if not self._graph or self._graph.max_len ~= max_len then
    local placeholder = hs.canvas.new({
      x = 0,
      y = 0,
      w = max_len * 2 + 2,
      h = menuHeight,
    })
    self._item:setIcon(placeholder:imageFromCanvas(), false)
    placeholder:delete()
  end
  self._graph = {data = graph_data, max_len = max_len}
end


-- Keeps the graph over its placeholder, which moves as other items in the
-- menu bar appear and go
function GraphItem:update()
  if not self._graph then return end
  local frame = menuitem.itemFrame(self._item)
  if not frame or frame.w == 0 then return end
  local width = self._graph.max_len * 2 + 2
  local x = frame.x + (frame.w - width) / 2
  local y = frame.y + (frame.h - menuHeight) / 2
  if not self._canvas then
    self._canvas = hs.canvas.new({x = x, y = y, w = width, h = menuHeight})
    -- macOS moves a window of a lower level down out of the menu bar
    self._canvas:level(hs.canvas.windowLevels.mainMenu + 1)
    self._canvas:behavior({"canJoinAllSpaces", "stationary"})
    -- Without a mouse callback clicks go through to the item
  else
    local cur = self._canvas:frame()
    if cur.x ~= x or cur.y ~= y then
      self._canvas:topLeft({x = x, y = y})
    end
  end
  menuitem.showUnlessFullscreen(self._canvas)
  menuitem.updateGraph(self._canvas, self._drawn, self._graph.data,
    self._graph.max_len, 0, 0, menuHeight)
end


-- Text is drawn by macOS in its menu bar text color, unlike widgets that
-- are drawn into an image
local TextItem = {}
TextItem.__index = TextItem


-- Hidden until the first text: an item with an empty title still takes
-- space
function TextItem.new(name)
  return setmetatable({
    -- See showItem()
    _item = nil,
    _name = name,
    _shown = nil,
  }, TextItem)
end


-- nil hides the item
function TextItem:show(text)
  if text == self._shown then return end
  if not text then
    self._item:removeFromMenuBar()
  else
    if not self._shown then
      showItem(self)
    end
    self._item:setTitle(hs.styledtext.new(text, {font = titleFont}))
  end
  self._shown = text
end


-- "createRight" creates the items of other modules to place right of
-- the battery
function menuitem:new(createRight)
  if createRight then createRight() end
  -- See showItem() for the name
  local battery = hs.menubar.new(true, "battery")
  local inst = {
    _widgets = {},
    _submenu = {},
    _canvas = hs.canvas.new({x = 0, y = 0, w = 1, h = menuHeight}),
    _item = battery,
    -- Each item is shown first after the previous one to be placed on its
    -- left
    _cpuItem = GraphItem.new("cpu"),
    -- Without a notch, see setNetGraphs()
    _inetItem = GraphItem.new("inet"),
    _routerItem = GraphItem.new("router"),
    -- Without a notch, see notch:statusTexts()
    _taskItem = TextItem.new("task"),
    _task = nil,
    _attentionItem = TextItem.new("attention"),
    _attention = nil,
    _prefixItem = TextItem.new("prefix"),
    _prefix = nil,
    _suffix = nil,
    _shownSuffix = nil,
    -- What the icon shows, so it is redrawn only on a change
    _iconKey = nil,
    _cache = {
      text = {
        objects = {},
        sizes = {}
      }
    }
  }
  self.__index = self
  inst._item:imagePosition(hs.menubar.imagePositions.imageLeft)
  return setmetatable(inst, self)
end


function menuitem:_setMenu()
  self._item:setMenu(self._submenu)
  setItemMenu(self._cpuItem, self._submenu)
  setItemMenu(self._prefixItem, self._submenu)
end


function menuitem:clear()
  self._widgets = {}
  self._prefix = nil
  self._suffix = nil
end


-- Widgets drawn the same way give the same key; graphs and indicators
-- change too often to compare
function menuitem:_widgetsKey()
  local parts = {}
  for _, widget in ipairs(self._widgets) do
    if widget.type == "graph" or widget.type == "indicator" then
      return nil
    end
    table.insert(parts, widget.type .. " " .. (widget.text or "") .. " "
      .. widget.width)
  end
  return table.concat(parts, "\n")
end


function menuitem:update()
  local key = self:_widgetsKey()
  if not key or key ~= self._iconKey then
    self:_updateIcon()
    self._iconKey = key
  end
  if self._suffix ~= self._shownSuffix then
    local title = hs.styledtext.new(self._suffix or "", {font = titleFont})
    self._item:setTitle(title)
    self._shownSuffix = self._suffix
  end
  self._prefixItem:show(self._prefix)
  self._taskItem:show(self._task)
  self._attentionItem:show(self._attention)
  self._cpuItem:update()
  self._inetItem:update()
  self._routerItem:update()
end


function menuitem:_updateIcon()
  while #self._canvas > 0 do
    self._canvas[#self._canvas] = nil
  end
  local curOffset = 0
  local totalWidth = 0
  for _, widget in ipairs(self._widgets) do

    if widget.type == "spacer" then
      curOffset = curOffset + widget.width
      totalWidth = totalWidth + widget.width

    elseif widget.type == "text" then
      self._canvas:insertElement({
        type = "text",
        frame = {
          x = curOffset,
          y = fontTopOffset,
          w = widget.width,
          h = menuHeight
        },
        text = widget.object
      })
      curOffset = curOffset + widget.width
      totalWidth = totalWidth + widget.width

    elseif widget.type == "graph" then
      local elements, width = menuitem.graphElements(
        widget.graph_data, widget.max_len, curOffset, 0, menuHeight)
      for _, element in ipairs(elements) do
        self._canvas:insertElement(element)
      end
      curOffset = curOffset + width
      totalWidth = totalWidth + width
    elseif widget.type == "indicator" then
      local width = 8
      self._canvas:insertElement({
        type = "rectangle",
        frame = {
          x = curOffset,
          y = 0,
          w = width,
          h = menuHeight
        },
        fillColor = {red = 0, green = 0, blue = 0},
        action = "fill"
      })
      self._canvas:insertElement({
        type = "rectangle",
        frame = {
          x = curOffset,
          y = 0,
          w = width,
          h = menuHeight
        },
        strokeColor = {red = 0.5, green = 0.5, blue = 0.5},
        action = "stroke"
      })
      local yOffset = 0
      for _, indicator in ipairs(widget.info) do
        self._canvas:insertElement({
          type = "rectangle",
          frame = {
            x = curOffset + 2,
            y = yOffset + 2,
            w = 4,
            h = 3
          },
          fillColor = indicator.color,
          action = "fill"
        })
        yOffset = yOffset + 3 + 2
      end
      curOffset = curOffset + width
      totalWidth = totalWidth + width
    end
  end

  self._canvas:size({w = totalWidth, h = menuHeight})
  local isMonocolorTemplate = false
  self._item:setIcon(self._canvas:imageFromCanvas(), isMonocolorTemplate)
end


-- hs.menubar:frame() flips "y" by the height of the item's screen and not
-- of the primary one, so on a screen of another height the item is off by
-- the difference. The screen is the one whose top it is then. Its height
-- stays that of the primary menu bar, which is taller with a notch.
function menuitem.itemFrame(item)
  local frame = item:frame()
  if not frame then return nil end
  local primaryHeight = hs.screen.primaryScreen():fullFrame().h
  for _, screen in ipairs(hs.screen.allScreens()) do
    local s = screen:fullFrame()
    local y = frame.y + primaryHeight - s.h
    if math.abs(y - s.y) <= 2 and frame.x >= s.x and frame.x < s.x + s.w then
      local menuBarHeight = screen:frame().y - s.y
      -- Zero with an auto hidden menu bar
      if menuBarHeight <= 0 then menuBarHeight = frame.h end
      return {x = frame.x, y = s.y, w = frame.w, h = menuBarHeight}
    end
  end
  return frame
end


-- Prefix is shown as a separate item on the left, since an item has a single
-- title
function menuitem:setPrefix(text)
  self._prefix = text
end


function menuitem:setSuffix(text)
  self._suffix = text
end


function menuitem:addText(text)
  self:addTextWithWidth(text, nil)
end


function menuitem:addTextWithWidth(text, width)
  local styledText = self._cache.text.objects[text]
  if not styledText then
    if count(self._cache.text.objects) > maxCacheSize then
      self._cache.text.objects = {}
    end
    styledText = hs.styledtext.new(text, {
      font = {name = "Courier", size = fontHeight},
      color = {red = 1, green = 1, blue = 1}
    })
    self._cache.text.objects[text] = styledText
  end

  local size = self._cache.text.sizes[text]
  if not size then
    if count(self._cache.text.sizes) > maxCacheSize then
      self._cache.text.sizes = {}
    end
    size = hs.drawing.getTextDrawingSize(styledText)
    self._cache.text.sizes[text] = size
  end

  if not width then
    width = math.ceil(size.w)
  end

  table.insert(self._widgets, {
    type = "text",
    text = text,
    object = styledText,
    width = width
  })
end


-- The graph in its own item, left of the widgets
function menuitem:setGraph(graph_data, max_len)
  self._cpuItem:set(graph_data, max_len)
end


-- The ping graphs left of the CPU graph, for a screen without the notch
-- ears; nil hides them
function menuitem:setNetGraphs(router_data, inet_data, max_len)
  self._inetItem:set(inet_data, max_len)
  self._routerItem:set(router_data, max_len)
end


-- The ear texts left of the ping graphs, see setNetGraphs(); nil hides
-- them
function menuitem:setTask(text)
  self._task = text
end


function menuitem:setAttention(text)
  self._attention = text
end


-- "fn" gets the point under the item, as notch:setClickCallback() does
local function setAnchoredClick(inst, fn)
  inst._onClick = function()
    local f = inst._item:frame()
    fn({x = f.x + f.w / 2, y = f.y + f.h, screen = hs.mouse.getCurrentScreen()})
  end
  if inst._item then inst._item:setClickCallback(inst._onClick) end
end


-- Same as notch:setClickCallback(): the items get the side of the ear
-- whose content they show
function menuitem:setEarClickCallback(fn)
  local sides = {
    {self._attentionItem, true},
    {self._routerItem, true},
    {self._taskItem, false},
    {self._inetItem, false},
  }
  for _, side in ipairs(sides) do
    setAnchoredClick(side[1], function(anchor) fn(side[2], anchor) end)
  end
end


function menuitem:addGraph(graph_data, max_len)
  table.insert(self._widgets, {
    type = "graph",
    graph_data = graph_data,
    max_len = max_len})
end


function menuitem:addIndicator(indicator)
  table.insert(self._widgets, {
    type = "indicator",
    info = indicator})
end


function menuitem:addSpacer(width)
  table.insert(self._widgets, {type = "spacer", width = width})
end


function menuitem:addSubmenuItem(title, fn, id)
  table.insert(self._submenu, {title = title, fn = fn, id = id})
  self:_setMenu()
end


function menuitem:setSubmenuItemTitle(id, title)
  for _, submenu in pairs(self._submenu) do
    if submenu.id == id then
      submenu.title = title
      break
    end
  end
  self:_setMenu()
end


function menuitem:setSubmenuItemEnabled(id, isEnabled)
  for _, submenu in pairs(self._submenu) do
    if submenu.id == id then
      submenu.disabled = not isEnabled
      break
    end
  end
  self:_setMenu()
end


function menuitem:addSubmenuSeparator()
  table.insert(self._submenu, {title = "-"})
  self:_setMenu()
end


function menuitem:addSubmenuCheckbox(title, checked, handler)
  table.insert(self._submenu, {
    title = title,
    checked=checked,
    fn = function(modifiers, item)
      item.checked = not item.checked
      self:_setMenu()
      handler(item.checked)
    end,
  })
  self:_setMenu()
end
