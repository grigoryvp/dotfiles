-- Git Manager UI, shown on requests from iterm/Scripts/AutoLaunch/gm.py

gm = {
  _newChooser = nil,
  _branchChooser = nil,
  _goChooser = nil,
  _rmChooser = nil,
  _rmConfirmChooser = nil,
  _mergeChooser = nil,
  _mergeFailedChooser = nil,
  _archiveChooser = nil,
  _archiveConfirmChooser = nil,
  _fetchChooser = nil,
  -- Unfiltered rows of the choosers we filter ourselves, by chooser
  _allChoices = {},
  -- "<host>/<path>" picked in _newChooser, waiting for a branch
  _newProject = nil
}


-- Calls an RPC registered by iterm/Scripts/AutoLaunch/gm.py. A task, since
-- osascript would block the main thread on the first automation prompt.
-- The expression goes in argv, so it needs no AppleScript escaping.
function gm:_invokeIterm(expression)
  local task = hs.task.new("/usr/bin/osascript", function(exitCode, _, stdErr)
    if exitCode ~= 0 then
      self:_logError(expression .. ": " .. stdErr)
    end
  end, {
    "-e", "on run argv",
    "-e", 'tell application id "com.googlecode.iterm2" to ' ..
      "invoke API expression (item 1 of argv)",
    "-e", "end run",
    expression
  })
  task:start()
end


-- One line, as log() in iterm/Scripts/AutoLaunch/workflow.py writes
function gm:_logError(message)
  print("ERROR: gm " .. message)
  local entry = message:gsub("%s*\n%s*", " | "):gsub("[ |]+$", "")
  observability:log("gm", entry)
end


-- String literal for an iTerm expression, where a backslash also starts
-- \(...) interpolation
function gm:_itermString(value)
  return '"' .. value:gsub('[\\"]', "\\%0") .. '"'
end


-- Written by iterm/Scripts/AutoLaunch/gm.py, read here and by
-- wox/plugins/single-file/gm.py
gm.CACHE_PATH = os.getenv("HOME") .. "/.cache/grigoryvp-gm/projects.json"


-- Muted to sit next to the chooser's default gray subtext
gm.HOST_COLORS = {
  ["github.com"] = {hex = "#4A9A62"},
  ["gitlab.com"] = {hex = "#D2692F"}
}


function gm:_hostText(host)
  local color = self.HOST_COLORS[host]
  if not color then
    return host
  end
  return hs.styledtext.new(host, {color = color})
end


function gm:_projectChoices()
  local cache = hs.json.read(self.CACHE_PATH)
  if not cache then
    return {{
      text = "No projects",
      subText = "Missing " .. self.CACHE_PATH,
      unfiltered = true
    }}
  end
  local choices = {}
  for _, project in ipairs(cache.projects) do
    table.insert(choices, {
      text = project.private and "🔐 " .. project.path or project.path,
      subText = self:_hostText(project.host),
      id = project.host .. "/" .. project.path,
      private = project.private
    })
  end
  return choices
end


function gm:_plainText(value)
  if type(value) == "userdata" then
    return value:getString()
  end
  return value or ""
end


-- 1 for a substring, 2 for a subsequence, nil for no match. compact is
-- query without whitespace
function gm:_matchRank(target, query, compact)
  if target:find(query, 1, true) then
    return 1
  end
  local pos = 1
  for i = 1, #compact do
    pos = target:find(compact:sub(i, i), pos, true)
    if not pos then
      return nil
    end
    pos = pos + 1
  end
  return 2
end


-- Substring hits go first, then subsequence ones in text only, so
-- "yandexgo" finds "yandex-cards-go". Each tier keeps the given order,
-- which keeps merge's active worktree on top
function gm:_filterChoices(choices, query)
  query = query:match("^%s*(.-)%s*$"):lower()
  if query == "" then
    return choices
  end
  local compact = query:gsub("%s+", "")
  local tiers = {{}, {}, {}}
  for _, choice in ipairs(choices) do
    local text = self:_plainText(choice.text):gsub("^🔐 ", ""):lower()
    local subText = self:_plainText(choice.subText):lower()
    local textRank = self:_matchRank(text, query, compact)
    local tier
    if choice.unfiltered or textRank == 1 then
      tier = 1
    elseif subText:find(query, 1, true) then
      tier = 2
    elseif textRank == 2 then
      tier = 3
    end
    if tier then
      table.insert(tiers[tier], choice)
    end
  end
  local filtered = {}
  for _, tier in ipairs(tiers) do
    table.move(tier, 1, #tier, #filtered + 1, filtered)
  end
  return filtered
end


-- hs.chooser filters by substring only. With queryChangedCallback set it
-- leaves filtering to us and ignores searchSubText
function gm:_filterOnQuery(chooser)
  chooser:queryChangedCallback(function(query)
    local filtered = self:_filterChoices(self._allChoices[chooser], query)
    chooser:choices(filtered)
    -- The best match goes first. Selecting a row in an empty table fails
    if #filtered > 0 then
      chooser:selectedRow(1)
    end
  end)
end


function gm:_showFiltered(chooser, choices)
  self._allChoices[chooser] = choices
  chooser:choices(choices)
  chooser:query("")
  chooser:show()
end


function gm:showNew()
  -- Choosers are never freed, see App:showSymbolPicker
  if not self._newChooser then
    -- Called once with the row on selection, and with nil on dismissal,
    -- up to twice per hide
    self._newChooser = hs.chooser.new(function(choice)
      if choice and choice.id then
        self:_showBranch(choice.id)
      end
    end)
    self:_filterOnQuery(self._newChooser)
  end
  -- Re-read on each show since the iTerm script refreshes the cache
  self:_showFiltered(self._newChooser, self:_projectChoices())
end


-- Same as CREATE_BRANCH in iterm/Scripts/AutoLaunch/gm.py
gm.DEFAULT_BRANCH = "new"
gm.LAST_BRANCH_SETTING = "gmLastBranch"


-- The branch is free text, so the only row mirrors the query for Enter to
-- select
function gm:_branchChoices(query)
  local branch = query:match("^%s*(.-)%s*$")
  if branch == "" then
    branch = self.DEFAULT_BRANCH
  end
  return {{text = branch, subText = "Branch for " .. self._newProject}}
end


function gm:_showBranch(project)
  if not self._branchChooser then
    self._branchChooser = hs.chooser.new(function(choice)
      if choice then
        hs.settings.set(self.LAST_BRANCH_SETTING, choice.text)
        self:_invokeIterm(
          "gm_new_done(project: " .. self:_itermString(self._newProject) ..
          ", branch: " .. self:_itermString(choice.text) .. ")"
        )
      end
    end)
    -- Fires on typing, pasting and show(), but not on query()
    self._branchChooser:queryChangedCallback(function(query)
      self._branchChooser:choices(self:_branchChoices(query))
    end)
  end
  self._newProject = project
  self._branchChooser:placeholderText("Branch for " .. project)
  -- show() selects the query text, so Enter reuses the last branch and
  -- typing replaces it
  local lastBranch = hs.settings.get(self.LAST_BRANCH_SETTING) or ""
  self._branchChooser:query(lastBranch)
  self._branchChooser:choices(self:_branchChoices(lastBranch))
  self._branchChooser:show()
end


-- Worktrees come from iterm/Scripts/AutoLaunch/gm.py as
-- {path = ..., project = "<host>/<path>", branch = ... or nil if detached}
function gm:_worktreeChoices(worktrees)
  local choices = {}
  for _, worktree in ipairs(worktrees) do
    table.insert(choices, {
      -- The worktree directory name
      text = worktree.path:match("[^/]+$"),
      subText = worktree.project .. " @ " .. (worktree.branch or "detached"),
      path = worktree.path
    })
  end
  if #choices == 0 then
    choices = {{
      text = "No worktrees",
      subText = "Create one with gm new",
      unfiltered = true
    }}
  end
  return choices
end


function gm:showGo(worktrees)
  if not self._goChooser then
    self._goChooser = hs.chooser.new(function(choice)
      if choice and choice.path then
        self:_invokeIterm(
          "gm_go_done(worktree: " .. self:_itermString(choice.path) .. ")"
        )
      end
    end)
    self:_filterOnQuery(self._goChooser)
  end
  self:_showFiltered(self._goChooser, self:_worktreeChoices(worktrees))
end


function gm:showRm(worktrees)
  if not self._rmChooser then
    self._rmChooser = hs.chooser.new(function(choice)
      if choice and choice.path then
        self:_invokeIterm(
          "gm_rm_done(worktree: " .. self:_itermString(choice.path) .. ")"
        )
      end
    end)
    self:_filterOnQuery(self._rmChooser)
    self._rmChooser:placeholderText("Worktree to remove")
  end
  self:_showFiltered(self._rmChooser, self:_worktreeChoices(worktrees))
end


-- Shown by iterm/Scripts/AutoLaunch/gm.py when the picked worktree has
-- unsaved work; reasons describes it
function gm:showRmConfirm(worktree, reasons)
  if not self._rmConfirmChooser then
    self._rmConfirmChooser = hs.chooser.new(function(choice)
      if choice and choice.path then
        self:_invokeIterm(
          "gm_rm_force(worktree: " .. self:_itermString(choice.path) .. ")"
        )
      end
    end)
  end
  local name = worktree:match("[^/]+$")
  self._rmConfirmChooser:placeholderText(name .. ": " .. reasons)
  -- Keep goes first, so a reflexive Enter removes nothing
  self._rmConfirmChooser:choices({
    {text = "Keep " .. name, subText = reasons},
    {
      text = "Remove " .. name .. " anyway",
      subText = "Loses " .. reasons,
      path = worktree
    }
  })
  self._rmConfirmChooser:query("")
  self._rmConfirmChooser:show()
end


-- active is the path of the active iTerm tab's worktree, if any
function gm:showMerge(worktrees, active)
  if not self._mergeChooser then
    self._mergeChooser = hs.chooser.new(function(choice)
      if choice and choice.path then
        self:_invokeIterm(
          "gm_merge_done(worktree: " .. self:_itermString(choice.path) .. ")"
        )
      end
    end)
    self:_filterOnQuery(self._mergeChooser)
    self._mergeChooser:placeholderText("Worktree to merge and remove")
  end
  local choices = self:_worktreeChoices(worktrees)
  -- The first row is selected on show
  for i, choice in ipairs(choices) do
    if choice.path == active then
      table.insert(choices, 1, table.remove(choices, i))
      break
    end
  end
  self:_showFiltered(self._mergeChooser, choices)
end


-- Shown by iterm/Scripts/AutoLaunch/gm.py when the picked worktree wasn't
-- merged; nothing to pick, any choice just hides it
function gm:showMergeFailed(worktree, reason)
  if not self._mergeFailedChooser then
    self._mergeFailedChooser = hs.chooser.new(function() end)
  end
  local name = worktree:match("[^/]+$")
  self._mergeFailedChooser:placeholderText(name .. ": " .. reason)
  self._mergeFailedChooser:choices({
    {text = name .. " not merged", subText = reason}
  })
  self._mergeFailedChooser:query("")
  self._mergeFailedChooser:show()
end


function gm:showArchive()
  if not self._archiveChooser then
    self._archiveChooser = hs.chooser.new(function(choice)
      if not (choice and choice.id) then
        return
      end
      if choice.private then
        self:_invokeIterm(
          "gm_archive_done(project: " .. self:_itermString(choice.id) .. ")"
        )
      else
        self:_showArchiveConfirm(choice.id)
      end
    end)
    self._archiveChooser:placeholderText("Project to archive")
    self:_filterOnQuery(self._archiveChooser)
  end
  self:_showFiltered(self._archiveChooser, self:_projectChoices())
end


-- project is "<host>/<path>" of a public project
function gm:_showArchiveConfirm(project)
  if not self._archiveConfirmChooser then
    self._archiveConfirmChooser = hs.chooser.new(function(choice)
      if choice and choice.project then
        self:_invokeIterm(
          "gm_archive_done(project: " ..
            self:_itermString(choice.project) .. ")"
        )
      end
    end)
  end
  local path = project:match("^[^/]+/(.+)$")
  self._archiveConfirmChooser:placeholderText(path .. " is public")
  -- Keep goes first, so a reflexive Enter archives nothing
  self._archiveConfirmChooser:choices({
    {text = "Keep " .. path, subText = "Public project"},
    {
      text = "Archive " .. path .. " anyway",
      subText = "Public project",
      project = project
    }
  })
  self._archiveConfirmChooser:query("")
  self._archiveConfirmChooser:show()
end


-- Clones come from iterm/Scripts/AutoLaunch/gm.py as "<host>/<path>"
function gm:_cloneChoices(clones)
  local choices = {}
  for _, clone in ipairs(clones) do
    local host, path = clone:match("^([^/]+)/(.+)$")
    table.insert(choices, {
      text = path,
      subText = self:_hostText(host),
      id = clone
    })
  end
  if #choices == 0 then
    choices = {{
      text = "No clones",
      subText = "Clone one with gm fetch <url>",
      unfiltered = true
    }}
  end
  return choices
end


function gm:showFetch(clones)
  if not self._fetchChooser then
    self._fetchChooser = hs.chooser.new(function(choice)
      if choice and choice.id then
        self:_invokeIterm(
          "gm_fetch_done(clone: " .. self:_itermString(choice.id) .. ")"
        )
      end
    end)
    self._fetchChooser:placeholderText("Clone to update")
    self:_filterOnQuery(self._fetchChooser)
  end
  self:_showFiltered(self._fetchChooser, self:_cloneChoices(clones))
end
