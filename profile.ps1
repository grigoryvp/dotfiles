try {
  # Very slow
  # Provides 'Write-Prompt'
  # Import-Module posh-git;
}
catch {
}

$_pathIntrinsics = $ExecutionContext.SessionState.Path;

function _path([array] $pathList) {
  return $_pathIntrinsics.GetUnresolvedProviderPathFromPSPath(
    [io.path]::combine([string[]]$pathList));
}

# Used for Elixir repl.
Remove-Alias -Force -Name iex

New-Alias -Name "grep" -Value "Select-String"

# For git to correctly show unicode files content.
$env:LANG = "en_US.UTF-8";
# Always install dependencies in .venv for pipenv.
$env:PIPENV_VENV_IN_PROJECT = 1
# Do not lock dependencies (very slow).
$env:PIPENV_SKIP_LOCK = 1
# Disable lockfile generation for pipenv (much faster install).
$env:PIPENV_SKIP_LOCK = 1
# Enable Python 2.7 apps to write into PowerShell console.
$env:PYTHONIOENCODING = "UTF-8"
# Don't collect Next.js telemetry data
$env:NEXT_TELEMETRY_DISABLED = 1

$COLOR_DGRAY = ([ConsoleColor]::DarkGray);
$COLOR_DYELLOW = ([ConsoleColor]::DarkYellow);
$COLOR_GREEN = ([ConsoleColor]::Green);
$COLOR_BLUE = ([ConsoleColor]::Blue);
$COLOR_MAGENTA = ([ConsoleColor]::Magenta);

function cdd() { Set-Location ~/Documents; }
function cdh() { Set-Location ~; }
# Shared with shell-cfg.sh and the Wox and iTerm plugins.
$_bookmarks = Get-Content ~/dotfiles/bookmarks.json | ConvertFrom-Json;
foreach ($_bookmark in $_bookmarks.PSObject.Properties) {
  $_dir = $_bookmark.Value.path;
  # The closure keeps this iteration's $_dir.
  Set-Item "function:$($_bookmark.Name)" { Set-Location $_dir }.GetNewClosure();
}
function mcd() { & mkdir $Args[0]; Set-Location $Args[0] }
#  Reopen in the existing vscode window
function c() { & code -r $Args }
function g() { & git $Args }

function gst() {
  $dirNameList = Get-ChildItem -Name -Directory;
  foreach ($dirName in $dirNameList) {
    if (!(Test-Path "$dirName\.git")) {
      Write-Host "not a git repo; " -NoNewline -ForegroundColor DarkCyan;
      Write-Host $dirName;
      continue;
    }
    Set-Location $dirName;
    $ret = & git status;
    $UP_MARKER = "Your branch is up to date with";
    $CLEAN_MARKER = "nothing to commit, working tree clean";
    if ($ret[1].Contains($UP_MARKER)) {
      Write-Host "up to date; " -NoNewline;
    }
    else {
      Write-Host "out of sync" -NoNewline -ForegroundColor Green;
      Write-Host "; " -NoNewline;
    }
    if ($ret[3].Contains($CLEAN_MARKER) -or $ret[4].Contains($CLEAN_MARKER)) {
      Write-Host "clean; " -NoNewline;
    }
    else {
      Write-Host "working tree changes" -NoNewline -ForegroundColor Red;
      Write-Host "; " -NoNewline;
    }
    Write-Host $dirName;
    Set-Location ..;
  }
}

function ahk() {
  # Restart if already running
  # if (Get-Process "AutoHotkey" -ErrorAction SilentlyContinue) { return; }
  Start-Process `
    autohotkey.exe `
    -ArgumentList "$($env:USERPROFILE)\dotfiles\keyboard.ahk" `
    -WindowStyle Hidden `
    -Verb RunAs;
}

function camera() {
  uvcc set auto_focus 0
  uvcc set absolute_focus 0
  uvcc set auto_white_balance_temperature 0
  uvcc set white_balance_temperature 6000
  uvcc set auto_exposure_mode 1
  uvcc set absolute_exposure_time 400
  uvcc set gain 20
}

# ============================================================================
# Windows-OSX-Linux consistency
# ============================================================================

function rmf($dst) {
  Remove-Item $dst -Recurse -Force -ErrorAction SilentlyContinue
}

function ll($dst) {
  lsd -l $dst
}

function vec() {
  python3 -m virtualenv .venv
}

function vea() {
  .\.venv\Scripts\activate.ps1
}

function ved() {
  deactivate
}

function ver() {
  Remove-Item .venv -Recurse -Force -ErrorAction SilentlyContinue
}

function uvc() {
  uv init
}

function uvi() {
  uv sync
}

function uva() {
  uv add $Args
}

function uvr() {
  uv run $Args
}

function uvp() {
  uv run python $Args
}

function uvm() {
  uv run python manage.py $Args
}

function uvs() {
  uv run python manage.py runserver $Args
}

# ============================================================================
# Tools
# ============================================================================

function Update-VscodeExt() {
  $cfgFileName = "package.json";
  if (-not (Test-Path $cfgFileName)) {
    Write-Error "$cfgFileName not found";
    return;
  }
  $cfg = Get-Content $cfgFileName | ConvertFrom-Json;

  $name = $cfg.name;
  if (-not $name) {
    Write-Error "'name' property not found in the $cfgFileName";
    return;
  }
  $publisher = $cfg.publisher;
  if (-not $publisher) {
    Write-Error "'publisher' property not found in the $cfgFileName";
    return;
  }
  $version = $cfg.version;
  if (-not $version) {
    Write-Error "'version' property not found in the $cfgFileName";
    return;
  }

  $verPartList = $version.split(".");

  $extRoot = "$env:USERPROFILE\.vscode\extensions"
  $extDir = "";
  # Try current version and all older build semver since installed
  # extension is often older than the development one.
  for ($i = [int]$verPartList[-1]; $i -ge 0; $i --) {
    $verPartList[-1] = $i
    $curVer = [System.String]::Join(".", $verPartList);
    $extDir = "$extRoot\$publisher.$name-$curVer";
    if (Test-Path $extDir) {
      break;
    }
  }
  if (-not (Test-Path $extDir)) {
    Write-Error "'$extRoot\$publisher.$name-$version...0' dir not found";
    return;
  }

  if (-not (Test-Path -Path $extDir/src)) {
    New-Item -Path $extDir/src -ItemType Directory | Out-Null;
  }
  Copy-Item *.js $extDir;
  Copy-Item *.json $extDir;
  Write-Output "Copied into $extDir";
  if (Test-Path -Path src) {
    Copy-Item src/*.js $extDir/src;
    Copy-Item src/*.json $extDir/src;
    Write-Output "Copied ./src into $extDir/src";
  }
}

function Start-Srv() {
  $name = "srv";
  $job = Get-Job -Name $name -ErrorAction SilentlyContinue;
  if ($job) {
    Write-Host "Already started";
    return;
  }
  $job = {
    Set-Location $Args[0];
    $driveName = 'site';
    $_Args = @{
      Name = $driveName
      PSProvider = 'FileSystem'
      Root = $PWD.Path
    };
    New-PSDrive @_Args;
    $listener = New-Object System.Net.HttpListener;
    $listener.Prefixes.Add("http://localhost:8080/");
    $listener.Start();
    while($listener.IsListening) {
      $context = $listener.GetContext();
      $url = $Context.Request.Url.LocalPath;
      if ($url -eq '/favicon.ico') {
        $Context.Response.Close();
        continue;
      }
      if ($url -eq '/_stop') {
        $listener.Stop();
        Remove-PSDrive -Name $driveName;
        return;
      }
      $ext = [System.IO.Path]::GetExtension($url);
      $context.Response.ContentType = @{
        '.htm' = 'text/html'
        '.html' = 'text/html'
        '.css' = 'text/css'
        '.svg' = 'image/svg+xml'
        '.png' = 'image/png'
        '.jpg' = 'image/jpeg'
        '.jepg' = 'image/jpeg'
      }[$ext];
      try {
        $data = Get-Content -AsByteStream -Path "$($driveName):$url";
        $context.Response.OutputStream.Write($data, 0, $data.Length);
      }
      catch {
        $context.Response.StatusCode = 404;
      }
      $Context.Response.Close();
    }
  };
  $job = Start-Job -Name $name -ArgumentList $PWD -ScriptBlock $job;
  Write-Host "Server job started";
}

function Stop-Srv() {
  $name = "srv";
  $job = Get-Job -Name $name -ErrorAction SilentlyContinue;
  if ($job) {
    try {
      Invoke-WebRequest -Uri 'http://localhost:8080/_stop';
    }
    catch {
    }
    Stop-Job -Name $name;
    Remove-Job -Name $name;
    Write-Host "Server job stopped";
  }
  else {
    Write-Host "No server job found";
  }
}

# Wox keeps settings in SQLite; sync only the rows listed here via
# wox-settings.sql, see the same block in shell-cfg.sh. WOX_CFG_KEYS holds
# "plugin_id:key" pairs from the plugin_settings table, WOX_CFG_WOX_KEYS holds
# keys of the wox_settings table.
$WOX_CFG_KEYS = @(
  "979d6363-025a-4f51-88d3-0b04e9dc56bf:Disabled",
  "5f815d98-27f5-488d-a756-c317ea39935b:Disabled",
  "a48dc5f0-dab9-4112-b883-b68129d6782b:Disabled",
  "95d041d3-be7e-4b20-8517-88dda2db280b:Disabled",
  "1af58721-6c97-4901-b291-620daf08d9c9:Disabled",
  "8f68a760-86a0-46a9-b331-58dcaf091daa:Disabled",
  "78fc701b-a87e-4d5f-a7f2-13cbad9f7d1d:Disabled",
  "b8f3d4e5-6c7a-4b9c-8d1e-2f3a4b5c6d7e:Disabled",
  "6cde8bec-3f19-44f6-8a8b-d3ba3712d04e:Disabled",
  "a3f7b8c2-d1e4-4f6a-9b0c-7e2d1a5f8b3e:Disabled"
);
$WOX_CFG_WOX_KEYS = @(
  "OnboardingFinished", "EnableAnonymousUsageStats", "EnableAutostart@windows");
$WOX_CFG_DB = _path(@("~", ".wox", "wox-user", "wox.db"));
$WOX_CFG_SQL = _path(@("~", "dotfiles", "wox-settings.sql"));

function Export-WoxCfg() {
  $lines = @("-- Generated by Export-WoxCfg; apply with Import-WoxCfg.");
  foreach ($key in $WOX_CFG_WOX_KEYS) {
    $lines += & sqlite3 $WOX_CFG_DB ".mode insert wox_settings" `
      "select key, value from wox_settings where key='$key';";
  }
  foreach ($pair in $WOX_CFG_KEYS) {
    $pluginId, $key = $pair -split ":", 2;
    $lines += & sqlite3 $WOX_CFG_DB ".mode insert plugin_settings" `
      "select plugin_id, key, value from plugin_settings where plugin_id='$pluginId' and key='$key';";
  }
  $lines -replace "^INSERT INTO", "INSERT OR REPLACE INTO" | Set-Content -Path $WOX_CFG_SQL;
}

function Import-WoxCfg() {
  Get-Content -Path $WOX_CFG_SQL -Raw | & sqlite3 $WOX_CFG_DB;
  if ($LASTEXITCODE -eq 0) { Write-Host "Restart Wox to apply."; }
}

$promptMsg = $null;

function Add-PromptMsg($msg) {
  Set-Variable -Name "promptMsg" -Value $msg -Scope Global;
  [Microsoft.PowerShell.PSConsoleReadLine]::InvokePrompt();
  $timer = New-Object System.Timers.Timer
  $timer.AutoReset = $false
  $timer.Interval = 1000
  Register-ObjectEvent -InputObject $timer -EventName Elapsed -Action {
    Set-Variable -Name "promptMsg" -Value $null -Scope Global;
    [Microsoft.PowerShell.PSConsoleReadLine]::InvokePrompt();
  }
  $timer.Enabled = $true
}

# Without this, returns cleared screen after any input.
Set-PSReadlineKeyHandler -Key Ctrl+l -ScriptBlock {
  [Microsoft.PowerShell.PSConsoleReadLine]::ClearScreen();
}

Set-PSReadlineKeyHandler -Key Ctrl+d -ScriptBlock {
  Add-PromptMsg "dbg";
}

# Very slow
# if (Get-Command "conda.exe" -ErrorAction SilentlyContinue) {
#   (& conda.exe shell.powershell hook) | Out-String | Invoke-Expression
# }

# After conda, which tries to replace prompt.
function prompt {
  Write-Host "[" -NoNewLine -ForegroundColor $COLOR_DGRAY;
  if ($promptMsg) {
    Write-Host $promptMsg -NoNewLine -ForegroundColor $COLOR_GREEN;
  }
  else {
    Write-Host "..." -NoNewLine -ForegroundColor $COLOR_DYELLOW;
  }
  Write-Host "] " -NoNewLine -ForegroundColor $COLOR_DGRAY;
  if ($env:USERPROFILE) {
    $location = $(Get-Location).ToString().Replace($env:USERPROFILE, "~");
  }
  else {
    $location = $(Get-Location).ToString().Replace($env:HOME, "~");
  }
  $locationItemList = $location.Replace("\", "/").Split("/");
  foreach ($locationItem in $locationItemList) {
    Write-Host $locationItem -NoNewLine -ForegroundColor $COLOR_MAGENTA;
    Write-Host "/" -NoNewLine -ForegroundColor $COLOR_BLUE;
  }
  Write-Host " $" -NoNewLine -ForegroundColor $COLOR_DGRAY;
  # Return something to replace default prompt.
  return " ";
}

if ($IsMacOS) {
  # Homebrew will refuse to link Ruby 2.7 over os-provided 2.3 version.
  $Env:PATH = "/usr/local/opt/ruby/bin:$Env:PATH";
  # Homebrew can --link Python, but modify path for consistancy with Ruby.
  $Env:PATH = "/usr/local/opt/python@3.8/bin:$Env:PATH";
}
if ($IsWindows) {
  # Not added by winget installed to path
  $path = _path(@("~", "apps", "AutoHotkey.AutoHotkey", "v2"));
  $Env:PATH = "$Env:PATH;$path";
  # Installed by cloning from git
  $path = _path(@("~", ".pyenv", "pyenv-win", "bin"));
  $Env:PATH = "$Env:PATH;$path";
}
