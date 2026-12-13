-- Log, tasks and notifications of the user's workflows, see
-- specs/observability.spec.md. Other processes write over HTTP (main.lua),
-- the UI reads the in-memory state, SQLite only keeps it across restarts.
observability = {
  -- By id
  _tasks = {},
  _notifications = {},
  -- The newest lines, oldest first
  _log = {},
  -- Orders the tasks: their start times may be lost or equal
  _seq = 0,
  _db = nil,
  _stmts = {},
  _listeners = {},
  _staleTimer = nil,
}

local logTailLen = 500
local staleCheckSec = 60
local staleNotification = "hammerspoon.stale"

-- Not fault tolerant by design: WAL without a sync on every commit keeps
-- the small writes from blocking the main thread, which also draws the UI.
local schema = [[
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
CREATE TABLE IF NOT EXISTS log (
  id INTEGER PRIMARY KEY,
  time REAL NOT NULL,
  source TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,
  source TEXT,
  title TEXT,
  state TEXT NOT NULL,
  text TEXT,
  start_sec REAL NOT NULL,
  update_sec REAL NOT NULL,
  finish_sec REAL
);
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  text TEXT NOT NULL,
  create_sec REAL NOT NULL,
  update_sec REAL NOT NULL
);
]]

local statements = {
  log = "INSERT INTO log (time, source, text) VALUES (?, ?, ?)",
  task = [[
    INSERT INTO tasks (id, seq, source, title, state, text, start_sec,
      update_sec, finish_sec)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT (id) DO UPDATE SET source = excluded.source,
      title = excluded.title, state = excluded.state, text = excluded.text,
      update_sec = excluded.update_sec, finish_sec = excluded.finish_sec
  ]],
  deleteTask = "DELETE FROM tasks WHERE id = ?",
  clearTasks = "DELETE FROM tasks WHERE state <> 'running'",
  notification = [[
    INSERT INTO notifications (id, source, text, create_sec, update_sec)
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT (id) DO UPDATE SET source = excluded.source,
      text = excluded.text, update_sec = excluded.update_sec
  ]],
  deleteNotification = "DELETE FROM notifications WHERE id = ?",
  clearNotifications = "DELETE FROM notifications",
  clearLog = "DELETE FROM log",
}


local function now()
  return hs.timer.secondsSinceEpoch()
end


-- Without start() the state is only in memory, as in tests.
function observability:start(dbPath)
  hs.fs.mkdir(dbPath:match("(.+)/"))
  local db = hs.sqlite3.open(dbPath)
  if not db then
    return print("ERROR: observability can't open " .. dbPath)
  end
  if db:exec(schema) ~= hs.sqlite3.OK then
    print("ERROR: observability schema: " .. db:errmsg())
    return db:close()
  end
  for row in db:nrows("SELECT * FROM tasks") do
    self._tasks[row.id] = row
    self._seq = math.max(self._seq, row.seq)
  end
  for row in db:nrows("SELECT * FROM notifications") do
    self._notifications[row.id] = row
  end
  local tail = {}
  local query = "SELECT time, source, text FROM log ORDER BY id DESC LIMIT "
  for row in db:nrows(query .. logTailLen) do
    table.insert(tail, 1, row)
  end
  self._log = tail
  for name, text in pairs(statements) do
    self._stmts[name] = db:prepare(text)
  end
  self._db = db
end


-- A failed write leaves the memory state right until a restart.
function observability:_write(name, ...)
  if not self._db then return end
  local stmt = self._stmts[name]
  stmt:bind_values(...)
  if stmt:step() ~= hs.sqlite3.DONE then
    print("ERROR: observability " .. name .. ": " .. self._db:errmsg())
  end
  stmt:reset()
end


-- "fn" gets the kind of the change: "log", "tasks" or "notifications"
function observability:onChange(fn)
  table.insert(self._listeners, fn)
end


function observability:_changed(kind)
  for _, fn in ipairs(self._listeners) do
    fn(kind)
  end
end


function observability:log(source, text)
  local entry = {time = now(), source = source, text = text}
  table.insert(self._log, entry)
  if #self._log > logTailLen then
    table.remove(self._log, 1)
  end
  self:_write("log", entry.time, source, text)
  self:_changed("log")
end


-- An update of an unknown task creates it: its start may be lost with a
-- restart, or the user deleted it while it ran.
function observability:_updateTask(id, source, title, update)
  local task = self._tasks[id]
  local time = now()
  if not task then
    self._seq = self._seq + 1
    task = {id = id, seq = self._seq, state = "running", start_sec = time}
    self._tasks[id] = task
  end
  task.source = source
  task.title = title or task.title
  task.update_sec = time
  update(task, time)
  self:_write("task", id, task.seq, task.source, task.title, task.state,
    task.text, task.start_sec, task.update_sec, task.finish_sec)
  self:_changed("tasks")
end


-- A late start or progress doesn't bring a finished task back.
function observability:taskStart(id, source, title, text)
  self:_updateTask(id, source, title, function(task)
    if task.state == "running" then
      task.text = text or task.text
    end
  end)
end


function observability:taskProgress(id, source, title, text)
  self:taskStart(id, source, title, text)
end


function observability:taskFinish(id, source, title, ok, text)
  self:_updateTask(id, source, title, function(task, time)
    task.state = ok and "success" or "error"
    task.text = text or task.text
    task.finish_sec = time
  end)
end


function observability:deleteTask(id)
  if not self._tasks[id] then return end
  self._tasks[id] = nil
  self:_write("deleteTask", id)
  self:_changed("tasks")
end


-- Running ones stay: they are deleted one by one.
function observability:clearTasks()
  for id, task in pairs(self._tasks) do
    if task.state ~= "running" then
      self._tasks[id] = nil
    end
  end
  self:_write("clearTasks")
  self:_changed("tasks")
end


-- The latest started task, the running one of them if "running"
function observability:latestTask(running)
  local latest = nil
  for _, task in pairs(self._tasks) do
    local fits = not running or task.state == "running"
    if fits and (not latest or task.seq > latest.seq) then
      latest = task
    end
  end
  return latest
end


-- Sources post their conditions on every check, so an unchanged one is
-- not written. Returns whether it changed.
function observability:notify(id, source, text)
  local item = self._notifications[id]
  if item and item.source == source and item.text == text then
    return false
  end
  local time = now()
  if not item then
    item = {id = id, create_sec = time}
    self._notifications[id] = item
  end
  item.source = source
  item.text = text
  item.update_sec = time
  self:_write("notification", id, source, text, item.create_sec, time)
  self:_changed("notifications")
  return true
end


function observability:deleteNotification(id)
  if not self._notifications[id] then return end
  self._notifications[id] = nil
  self:_write("deleteNotification", id)
  self:_changed("notifications")
end


function observability:clearNotifications()
  self._notifications = {}
  self:_write("clearNotifications")
  self:_changed("notifications")
end


function observability:hasNotifications()
  return next(self._notifications) ~= nil
end


function observability:clearLog()
  self._log = {}
  self:_write("clearLog")
  self:_changed("log")
end


local function sorted(byId, key)
  local items = {}
  for _, item in pairs(byId) do
    table.insert(items, item)
  end
  table.sort(items, function(a, b) return a[key] > b[key] end)
  return items
end


-- Arrays, newest first; the log oldest first
function observability:state()
  return {
    tasks = sorted(self._tasks, "seq"),
    notifications = sorted(self._notifications, "create_sec"),
    log = self._log,
  }
end


-- Posted on every check, so a notification deleted by the user comes back
-- while the config stays stale. "loadSec" is when the config was loaded.
function observability:startStaleCheck(srcDir, loadSec)
  local function check()
    -- Read by App:loadSymbols()
    local paths = {srcDir .. "../symbols.csv"}
    for file in hs.fs.dir(srcDir) do
      -- Tests aren't loaded
      local loaded = file ~= "test.lua"
      if loaded and (file:match("%.lua$") or file:match("%.html$")) then
        table.insert(paths, srcDir .. file)
      end
    end
    local changed = {}
    for _, path in ipairs(paths) do
      local mtime = hs.fs.attributes(path, "modification")
      if mtime and mtime > loadSec then
        table.insert(changed, path:match("[^/]+$"))
      end
    end
    if #changed == 0 then
      return self:deleteNotification(staleNotification)
    end
    table.sort(changed)
    self:notify(staleNotification, "hammerspoon",
      "Hammerspoon config changed: " .. table.concat(changed, ", ")
      .. ". Reload it")
  end
  check()
  self._staleTimer = hs.timer.doEvery(staleCheckSec, check)
end
