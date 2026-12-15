-- Tests of gm, run by hammerspoon/test.lua after its own.

-- Same vectors as wox/tests/test_gm.py for iterm_string()
assert(gm:_itermString("plain") == '"plain"')
assert(gm:_itermString('a"b\\c') == [["a\"b\\c"]])
assert(gm:_itermString([[\(x)]]) == [["\\(x)"]])
assert(gm:_itermString("") == '""')


local function cacheWith(projects)
  replaceHs(hs.json, "read", function(path)
    assert(path == gm.CACHE_PATH)
    return projects and {projects = projects}
  end)
end


cacheWith({
  {host = "github.com", path = "o/a", private = true},
  {host = "x.org", path = "g/b", private = false}
})
local rows = gm:_projectChoices()
assert(#rows == 2)
assert(rows[1].text == "🔐 o/a")
assert(rows[1].id == "github.com/o/a" and rows[1].private == true)
-- Hosts without a color stay plain text
assert(rows[2].text == "g/b" and rows[2].subText == "x.org")
assert(rows[2].id == "x.org/g/b" and rows[2].private == false)
restoreHs()
cacheWith(nil)
rows = gm:_projectChoices()
assert(#rows == 1 and rows[1].text == "No projects" and rows[1].unfiltered)
assert(#gm:_filterChoices(rows, "zzz") == 1)
restoreHs()


rows = gm:_worktreeChoices({
  {path = "/u/Documents/r--feat", project = "github.com/o/r", branch = "feat/x"},
  {path = "/u/Documents/r--old", project = "github.com/o/r"}
})
assert(rows[1].text == "r--feat")
assert(rows[1].subText == "github.com/o/r @ feat/x")
assert(rows[1].path == "/u/Documents/r--feat")
assert(rows[2].subText == "github.com/o/r @ detached")
rows = gm:_worktreeChoices({})
assert(#rows == 1 and rows[1].text == "No worktrees" and rows[1].unfiltered)
assert(rows[1].path == nil)


rows = gm:_cloneChoices({"github.com/o/r", "x.org/g/s/r"})
assert(rows[1].text == "o/r" and rows[1].id == "github.com/o/r")
assert(rows[2].text == "g/s/r" and rows[2].subText == "x.org")
rows = gm:_cloneChoices({})
assert(#rows == 1 and rows[1].text == "No clones" and rows[1].unfiltered)
assert(rows[1].id == nil)


gm._newProject = "github.com/o/r"
assert(gm:_branchChoices("  feat/x ")[1].text == "feat/x")
assert(gm:_branchChoices("   ")[1].text == "new")
assert(gm:_branchChoices("")[1].text == "new")
rows = gm:_branchChoices("x")
assert(#rows == 1 and rows[1].subText == "Branch for github.com/o/r")


-- Chooser flows. The mock keeps what gm sets; show() doesn't call the
-- query callback, so rows shown must be set explicitly
local function newChooser(completion)
  local chooser = {complete = completion, rows = {}, text = ""}
  function chooser:choices(choices) self.rows = choices end
  function chooser:query(text) self.text = text end
  function chooser:placeholderText(text) self.placeholder = text end
  function chooser:selectedRow(row) self.selected = row end
  function chooser:queryChangedCallback(fn) self.queryChanged = fn end
  function chooser:show() self.shown = true end
  return chooser
end


local function texts(choices)
  local result = {}
  for _, choice in ipairs(choices) do
    table.insert(result, choice.text)
  end
  return table.concat(result, ",")
end


-- The iTerm expressions gm invokes, instead of running osascript
local invoked = {}
replaceHs(hs, "chooser", {new = newChooser})
replaceHs(hs.task, "new", function(app, callback, args)
  table.insert(invoked, args[#args])
  return {start = function() end}
end)
local settings = {gmLastBranch = "old"}
replaceHs(hs.settings, "get", function(name) return settings[name] end)
replaceHs(hs.settings, "set", function(name, value) settings[name] = value end)


local worktrees = {
  {path = "/d/a", project = "p"},
  {path = "/d/b", project = "p"},
  {path = "/d/c", project = "p"}
}
local function paths(choices)
  local result = {}
  for _, choice in ipairs(choices) do
    table.insert(result, choice.path)
  end
  return table.concat(result, ",")
end
gm:showMerge(worktrees, "/d/c")
local merge = gm._mergeChooser
assert(merge.shown and paths(merge.rows) == "/d/c,/d/a,/d/b")
assert(paths(gm._allChoices[merge]) == "/d/c,/d/a,/d/b")
-- Typing keeps the active worktree first within its tier
merge.queryChanged("p")
assert(paths(merge.rows) == "/d/c,/d/a,/d/b" and merge.selected == 1)
gm:showMerge(worktrees, nil)
assert(paths(merge.rows) == "/d/a,/d/b,/d/c")
gm:showMerge(worktrees, "/d/x")
assert(paths(merge.rows) == "/d/a,/d/b,/d/c")
merge.complete(merge.rows[2])
assert(invoked[#invoked] == [[gm_merge_done(worktree: "/d/b")]])


gm:showRmConfirm("/d/r--x", "1 unpushed commits")
local confirm = gm._rmConfirmChooser
assert(confirm.rows[1].text == "Keep r--x" and confirm.rows[1].path == nil)
local count = #invoked
confirm.complete(confirm.rows[1])
confirm.complete(nil)
assert(#invoked == count)
confirm.complete(confirm.rows[2])
assert(invoked[#invoked] == [[gm_rm_force(worktree: "/d/r--x")]])


gm:showRm(worktrees)
gm._rmChooser.complete(gm._rmChooser.rows[1])
assert(invoked[#invoked] == [[gm_rm_done(worktree: "/d/a")]])


gm:showGo({})
local go = gm._goChooser
count = #invoked
go.complete(nil)
go.complete(go.rows[1])
assert(go.rows[1].text == "No worktrees" and #invoked == count)
go.complete({path = '/d/a"b'})
assert(invoked[#invoked] == [[gm_go_done(worktree: "/d/a\"b")]])


cacheWith({
  {host = "github.com", path = "o/a", private = true},
  {host = "github.com", path = "o/b", private = false}
})
gm:showArchive()
local archive = gm._archiveChooser
archive.complete(archive.rows[1])
assert(invoked[#invoked] == [[gm_archive_done(project: "github.com/o/a")]])
count = #invoked
archive.complete(archive.rows[2])
assert(#invoked == count)
local archiveConfirm = gm._archiveConfirmChooser
assert(archiveConfirm.shown)
assert(texts(archiveConfirm.rows) == "Keep o/b,Archive o/b anyway")
archiveConfirm.complete(archiveConfirm.rows[1])
assert(#invoked == count)
archiveConfirm.complete(archiveConfirm.rows[2])
assert(invoked[#invoked] == [[gm_archive_done(project: "github.com/o/b")]])


gm:showFetch({"github.com/o/a", "x.org/g/b"})
local fetch = gm._fetchChooser
assert(fetch.shown and texts(fetch.rows) == "o/a,g/b")
fetch.queryChanged("x.org")
assert(texts(fetch.rows) == "g/b")
fetch.complete(fetch.rows[1])
assert(invoked[#invoked] == [[gm_fetch_done(clone: "x.org/g/b")]])
gm:showFetch({})
count = #invoked
fetch.complete(fetch.rows[1])
assert(#invoked == count)


gm:showNew()
local new = gm._newChooser
count = #invoked
new.complete(nil)
new.complete({text = "No projects"})
assert(gm._branchChooser == nil)
new.complete(new.rows[2])
local branch = gm._branchChooser
-- The last branch is prefilled, so Enter reuses it
assert(branch.shown and branch.text == "old" and texts(branch.rows) == "old")
assert(branch.placeholder == "Branch for github.com/o/b")
branch.queryChanged(" feat ")
assert(texts(branch.rows) == "feat")
branch.complete(branch.rows[1])
assert(settings.gmLastBranch == "feat")
assert(invoked[#invoked] ==
  [[gm_new_done(project: "github.com/o/b", branch: "feat")]])
assert(#invoked == count + 1)

restoreHs()
for _, name in ipairs({
  "_newChooser", "_branchChooser", "_goChooser", "_rmChooser",
  "_rmConfirmChooser", "_mergeChooser", "_archiveChooser",
  "_archiveConfirmChooser", "_fetchChooser"
}) do
  gm[name] = nil
end
gm._allChoices = {}
gm._newProject = nil


-- Failed iTerm calls of Hammerspoon itself go to the observability log
gm:_logError("gm_go_done(x): line1\n  line2\n")
local log = observability:state().log
assert(log[#log].source == "gm")
assert(log[#log].text == "gm_go_done(x): line1 | line2")
