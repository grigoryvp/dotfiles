function New-Hardlink() { New-Item -ItemType HardLink -Force @args; }
function New-Softlink() { New-Item -ItemType SymbolicLink -Force @args; }
function New-Dir() { New-Item -ItemType Directory -Force @args; }
function New-File() { New-Item -ItemType File -Force @args; }

class App {

  #region Instance properties
  $_ver = "1.0.26";
  $_isTest = $false;
  $_isFull = $false;
  $_isUpdateEnv = $false;
  $_isPublic = $false;
  $_POST_INSTALL_MSG = "";
  $_keepassdb = $null;
  $_pass = $null;
  $_cfgDirLinux = $null;
  $_cfgDir = $null;
  $_psDir = $null;
  $_pathIntrinsics = $null;
  $_github = @{
    user = "foo";
    pass = "bar";
    token = "baz";
  };
  $_mqtt = @{
    url = $null;
    user = $null;
    pass = $null;
  };
  $_vk = @{
    cc_token = $null;
  };
  # Selected in the menu, same as in configure_macos.sh
  $_use = @{
    passwords = $true;
    tailscale = $true;
    couchdb = $true;
    etcd = $true;
    anki = $true;
    steam = $false;
  };
  #endregion


  App($argList, $pathIntrinsics) {
    $this._pathIntrinsics = $pathIntrinsics;
    $this._isTest = ($argList.Contains("--test"));
    $this._isFull = ($argList.Contains("--full"));
    $this._isUpdateEnv = ($argList.Contains("--update-env"));
    # Do not touch private info like passwords, personal kb etc.
    $this._isPublic = ($argList.Contains("--public"));
    if ($this._isPublic) {
      foreach ($name in @("passwords", "tailscale", "couchdb", "etcd")) {
        $this._use[$name] = $false;
      }
    }
    # Version-controlled dir with scripts, powershell config, passwords etc.
    $this._cfgDirLinux = "~/dotfiles";
    $this._cfgDir = $this._path(@("~", "dotfiles"));
    $this._psDir = $this._path(@("~", "Documents", "PowerShell"));
    $this._POST_INSTALL_MSG = @"
      Config complete. Manual things to do
      - Reboot and make --full configuration
      - Load X-Mouse Button Control settings
        * Disable 'Settings/Pointer/Change cursor when move to scroll'
        * Map Mouse4 => 'change movement to scroll' with setings:
          * Sensitivity 1
          * Invert axis
      - Disable adaptive contrast for the built-in Intel GPU, if any
      - "Change Proxy Settings", Turn off "Automatically Detect Settings"
      - Add C-S-4-5-6 as en-ru-js hotkeys in Time/Lang/Typing/Advanced/Keys
      - Unassign switch between languages in Time/Lang/Typing/Advanced/Keys
      - copy lang settings via Time/Lang/Administrative"
      - Disable spam in /System/Notification/Additional
      - Disable autostart in /Apps
      - Disable autostart in Task Manager
      - Disable autostart in Task Scheduler
      - Disable snap assist
      - Disable touchpad click and set maximum speed
      - Pin Term, VSCode, Web, Double, Pass, Tg, Spark, NotionC, Trello
      - Uninstall 'OneDrive' and other software
      - Login and sync browser
      - Switch nVidia display mode to "optimus" and drag gpu activity icon
      - Set Settings/Accounts/Sign-in/Sign-in to "Every time"
      - Set Settings/System/Power/Saver/Auto to "Never"
      - Uncheck "Sniping tool" in Settings/Accessibility/Keyboard
      - Set terminal "Color Schemes" default to "Tango Dark"
      - Disable ASUS "lightingservice", if any
      - Disable G-Sync in the nVidia settings
      - Disable the "SSDP Discovery" service
      - Disable Battle.net launcher "gpu acceleration"
      - Configure Win11 for top taskbar with small icons
      - Set nVidia shader cache size to 100Gb
      - Disable hyper-threading and energy-saving cores
"@;
  }


  configure() {
    Write-Host "Running configuration script v$($this._ver)";
    $id = [Security.Principal.WindowsIdentity]::GetCurrent();
    $principal = [Security.Principal.WindowsPrincipal]::new($id);
    $role = [Security.Principal.WindowsBuiltInRole]::Administrator;
    if (-not $principal.IsInRole($role)) {
      throw "Run this script as administrator";
    }

    # Interactive
    $this._selectComponents();
    # For 'Install-Module'
    Set-PSRepository -Name "PSGallery" -InstallationPolicy Trusted;

    if (-not $this._isTest) {
      if (-not (Test-Path -Path "$($this._cfgDir)")) {
        New-Dir -Path "$($this._cfgDir)";
      }
    }

    # Auto-created by PowerShell 5.x until 6.x+ is a system default.
    # Create and set hidden attribute to exclude from 'ls'.
    if (-not $this._isTest) {
      $oldPsDir = $this._path(@("~", "Documents", "WindowsPowerShell"));
      if (-not (Test-Path -Path "$oldPsDir")) {
        Write-Host "Creating dir $oldPsDir";
        $ret = & New-Dir -Path "$oldPsDir";
        $ret.Attributes = 'Hidden';
      }
      else {
        Write-Host "$oldPsDir already exists";
      }
    }

    # PowerShell config is loaded from this dir.
    # Create and set hidden attribute to exclude from 'ls'.
    if (-not $this._isTest) {
      if (-not (Test-Path -Path "$($this._psDir)")) {
        Write-Host "Creating dir $($this._psDir)";
        $ret = & New-Dir -Path "$($this._psDir)";
        $ret.Attributes = 'Hidden';
      }
      else {
        Write-Host "$($this._psDir) already exists";
      }
    }
  
    Write-Host "Downloading let's encrypt root certificate..."
    $url = "https://letsencrypt.org/certs/isrgrootx1.pem";
    $certFile = $this._path(@("~", "isrgrootx1.pem"));
    Invoke-WebRequest $url -OutFile $certFile
    $this._setEnv("MQTT_CERT", $certFile);

    # Game compatibility
    $this._setEnv("OPENSSL_ia32cap", "~0x20000000");

    # uv tool install target
    $this._addToPath($this._path(@("~", ".local", "bin")));

    if (-not $this._isTest) {
      # Ensure at least 1.9 version for "add to path" manifest flag
      & winget upgrade winget;
      # Enable install from manifests
      & winget settings --enable LocalManifestFiles
    }

    $this._installApp("Microsoft.VCRedist.2015+.x64");
    # Requires reboot for a second stage install
    $this._installWsl();
    $this._installPowershellModule("posh-git");
    $this._installPowershellModule("WindowsCompatibility");
    $this._generateSshKey();
    $this._setPowerOptions();
    $this._setDebounceOptions();
    $this._setTouchpadOptions();
    $this._setInputMethodOptions();
    $this._installBinApp("Git.Git", $this._path(
      @(${env:ProgramFiles}, "Git", "cmd")));
    # Clone without keys via HTTPS
    $this._getFilesFromGit();
    $this._installLocationApp("AutoHotkey.AutoHotkey", "");
    $this._uninstallApp("Microsoft.OneDrive");
    $this._uninstallApp("Microsoft.Teams");
    $this._uninstallApp("Copilot");
    # TODO: Need version 2.20.4, in 2.20.5 "{WAITMS:100}{LMB}" does not work.
    # https://dvps.highrez.co.uk/downloads/XMouseButtonControlSetup.2.20.4.exe
    # Auto registers to run on startup
    $this._installApp("Highresolution.X-MouseButtonControl");
    $this._installBinApp("KeePassXCTeam.KeePassXC", $this._path(
      @($env:ProgramFiles, "KeePassXC")));
    $this._installBinApp("Microsoft.VisualStudioCode", $this._path(
      @($env:LOCALAPPDATA, "Programs", "Microsoft VS Code", "bin")));
    $this._configureVscode();
    # Better ls
    $this._installApp("lsd-rs.lsd");
    $this._configureLsd();
    # TODO: install batteryinfoview via winget like "NirSoft.WifiInfoView"
    # this._installLocationApp("NirSoft.BatteryInfoView", "")
    # $this._configureBatteryInfoView();
    $this._installApp("strayge.tray-monitor");
    # Task manager
    $this._installApp("Ray-lea.Argus");
    # Portable exe; _configureWox starts it once to create the settings db
    $this._installMachineApp("Wox.Wox");
    # For the wox-settings.sql import
    $this._installMachineApp("SQLite.SQLite");
    $this._configureWox();
 
    if ($this._use.passwords) {
      $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
      $sshUploaded = (Test-Path -Path "$markerPath");
      # Interactive.
      if (-not $sshUploaded -or $this._isUpdateEnv) {
        $this._askForCredentials();
        $this._setEnv("MQTT_URL", $this._mqtt.url);
        $this._setEnv("MQTT_USER", $this._mqtt.user);
        $this._setEnv("MQTT_PASS", $this._mqtt.pass);
        $this._setEnv("VK_CC_TOKEN", $this._vk.cc_token);
      }
      if (-not $sshUploaded) {
        $this._uploadSshKey();
      }
      # Re-clone with SSH keys
      $this._getFilesFromGit();
      # Interactive
      if ($this._use.couchdb) {
        $this._writeEnvPassword("COUCHDB_PASSWORD", "couchdb");
      }
      if ($this._use.etcd) {
        $this._writeEnvPassword("ETCD_PASSWORD", "etcd");
      }
      if ($this._use.tailscale) {
        $this._writeEnvPassword("SCREEN_MCP_TOKEN", "screen-mcp");
      }
    }

    if ($this._use.tailscale) {
      $this._installBinApp("Tailscale.Tailscale", $this._path(
        @($env:ProgramFiles, "Tailscale")));
      # For couchdb-sync.sh and etcd-sync.sh
      $this._installMachineApp("MikeFarah.yq");
      # Interactive
      $this._loginTailscale();
    }
    if ($this._use.couchdb) {
      $this._configureCouchdb();
      # Peers for the sync are found via Tailscale
      if ($this._use.tailscale) {
        $this._serveTcp("CouchDB", @(5984));
        $this._configureCouchdbSync();
      }
    }
    if ($this._use.etcd) {
      $this._installMachineApp("etcd-io.etcd");
      # Members of the cluster are found and talk via Tailscale
      if ($this._use.tailscale) {
        $this._serveTcp("etcd", @(2379, 2380));
        $this._configureEtcd();
      }
      else {
        Write-Host "etcd is installed but not configured: it needs Tailscale";
      }
    }
    if ($this._use.tailscale) {
      if ($this._envPassword("SCREEN_MCP_TOKEN")) {
        $this._installMachineApp("astral-sh.uv");
        $this._configureScreenMcp();
      }
      else {
        Write-Host "Skipping screen-mcp: its token is not loaded";
      }
    }
    if ($this._use.anki) {
      $this._installApp("Anki.Anki");
    }
    if ($this._use.steam) {
      $this._installApp("Valve.Steam");
    }

    # After additional files are received
  
    # TODO: wait for https://github.com/microsoft/winget-pkgs/pull/178129,
    $this._installAppFromManifest("EFLFE.PingoMeter");
    $this._configurePingoMeter();

    # Register startup after all additional files are received since
    # starting apps like autohotkey blocks config files
    $this._registerPingometerStartup();
    $this._registerAutohotkeyStartup();
    # TODO: wait for BatteryInfoView install
    # $this._registerBatteryInfoViewStartup();

    # Interactive
    $this._mapKeyboard();

    # Interactive
    $this._disableModernStandby();

    # Interactive.
    $this._installFonts();

    $this._getXiWindows();
    $this._getTools();
    if ($this._use.couchdb) {
      $this._installMachineApp("astral-sh.uv");
      $this._configurePeriodic();
    }
    else {
      Write-Host "Periodic tasks not configured: they need CouchDB";
    }
    $this._getAgents();
    $this._getSkills();

    # Symlink PowerShel config file into PowerShell config dir.
    if (-not $this._isTest) {
      $src = $this._path(@($this._cfgDir, "profile.ps1"));
      $dst = $this._path(@($this._psDir, "profile.ps1"));
      if (Test-Path -Path "$dst") {
        Remove-Item "$dst" -Recurse -Force;
      }
      Write-Host "Creating softlink $src => $dst";
      # Hardlink is overwritten by powershell
      New-Softlink -Path "$($this._psDir)" -Name "profile.ps1" -Value "$src";
    }

    # Create git config with link to the git-cfg.toml
    if (-not $this._isTest) {
      $src = $this._path(@($this._cfgDir, ".gitconfig"));
      $dst = $this._path(@("~", ".gitconfig"));
      if (Test-Path -Path "$dst") {
        Remove-Item "$dst" -Recurse -Force;
      }
      $content = "[include]`npath = `"$($this._cfgDirLinux)/git-cfg.toml`"`n";
      New-File -Path "~" -Name ".gitconfig" -Value "$content";
    }

    if (-not (Test-Path -Path ".editorconfig")) {
        $src = $this._path(@($this._cfgDir, ".editorconfig"));
        Copy-Item -Path "$src" -Destination . -Force;
    }

    # Hide search in the taskbar
    $path = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Search"
    Set-ItemProperty -Path $path -Name SearchboxTaskbarMode -Value 0

    # Optional installs after reboot
    if ($this._isFull) {
      # TODO: add to PATH during install
      $this._installApp("jdx.mise");
      # for diff-so-fancy
      $this._installBinApp("StrawberryPerl.StrawberryPerl",
        "C:\Strawberry\perl\bin\");
      # nvm command
      $this._installBinAppWithVer(
        "CoreyButler.NVMforWindows",
        $this._path(@($env:APPDATA, "nvm")),
        # version 1.1.12 fails "non-terminal" execution
        "1.1.11");
      # For nvm command to work in an existing terminal
      $env:NVM_HOME = $this._path(@($env:APPDATA, "nvm"));
      # Node.js
      Write-Host "Installing latest nodejs";
      & nvm on
      & nvm install latest
      & nvm use latest
      $nodePath = $this._path(@($env:ProgramFiles, "nodejs"));
      if (-not (Test-Path -Path $nodePath)) {
        throw "run 'nvm use latest' manually";
      }
      if (-not $env:PATH.Contains($nodePath)) {
        $env:PATH = "${env:PATH};$nodePath";
      }
      Write-Host "Updating npm"
      & npm install -g npm@latest
      # Better diff
      & npm install -g diff-so-fancy
      # USB camera control
      & npm install -g uvcc
      # General-purpose messaging.
      $this._installApp("Telegram.TelegramDesktop");
      # "Offline" google apps support and no telemetry delays line in "Edge".
      $this._installApp("Google.Chrome");
      # file management
      $this._installApp("alexx2000.DoubleCommander");
      # PDF view, this is the last version that supports bookmarks save
      $this._installAppWithVer("Foxit.FoxitReader", "2023.2.0.21408");
      # Better process maangement
      $this._installApp("Microsoft.Sysinternals.ProcessExplorer");
      # Desktop recording.
      $this._installApp("OBSProject.OBSStudio");
      # TODO: configure to save position on exit
      $this._installApp("clsid2.mpc-hc");
      # ag command, "the silver searcher"
      $this._installApp("JFLarvoire.Ag");
      # screenshot tool, "sniping tool" corrupts colors
      $this._installApp("Flameshot.Flameshot");
      $this._configureFlameshot();
      # for g-helper
      $this._installApp("Microsoft.DotNet.DesktopRuntime.7");
      $this._installApp("serge.g-helper");
      # for mosquitto_pub
      $this._installBinApp("EclipseFoundation.Mosquitto", $this._path(
        @($env:ProgramFiles, "mosquitto")));
      # for keylight control
      $this._installApp("Elgato.ControlCenter");
      # ChatGPT
      $this._installApp("9NT1R1C2HH7J");
      # Notion App
      $this._installApp("Notion.Notion");
      # Notion Calendar
      $this._installApp("Notion.NotionCalendar");
      # Torrent client
      $this._installApp("Transmission.Transmission");
      # Video player
      $this._installApp("VideoLAN.VLC");
      # Trello
      $this._installApp("9NBLGGH4XXVW");
      # Spark email client
      $this._installApp("XPFCS9QJBKTHVZ");
      # Remote keyboard and mouse
      $this._installApp("Deskflow.Deskflow");
      # htop
      $this._installApp("marlocarlo.pstop");
      # Discord client
      $this._installApp("Discord.Discord");
      # EpicGames client
      $this._installApp("EpicGames.EpicGamesLauncher");
    }

    if ($this._isTest) {
      Write-Host "Test complete";
    }
    else {
      Write-Host $this._POST_INSTALL_MSG;
      # Last, otherwise lost in the output above
      if ($this._use.etcd -and $this._use.tailscale) {
        $this._checkEtcd();
      }
    }
  }


  # Sets $_use to the selected components
  _selectComponents() {
    if ($this._isTest) { return; }
    $items = @(
      @("passwords", "Load passwords"),
      @("tailscale", "Tailscale (with screen MCP)"),
      @("couchdb", "CouchDB (sync needs Tailscale)"),
      @("etcd", "etcd (adds to cluster)"),
      @("anki", "Anki"),
      @("steam", "Steam")
    );
    Write-Host "Select what to set up: number to toggle, space to continue";
    while ($true) {
      for ($i = 0; $i -lt $items.Count; $i++) {
        $mark = " ";
        if ($this._use[$items[$i][0]]) { $mark = "x"; }
        Write-Host "  $($i + 1) [$mark] $($items[$i][1])";
      }
      $key = "";
      while ($key -notmatch "^[ 1-$($items.Count)]$") {
        $key = [string][System.Console]::ReadKey($true).KeyChar;
      }
      if ($key -eq " ") { break; }
      $name = $items[[int]$key - 1][0];
      $this._use[$name] = -not $this._use[$name];
      # Back to the first item to redraw the list in place
      Write-Host -NoNewLine "$([char]27)[$($items.Count)A";
    }

    # A previous run may have saved the passwords
    if (-not $this._use.passwords) {
      if ($this._use.couchdb -and -not $this._envPassword("COUCHDB_PASSWORD")) {
        Write-Host "Skipping CouchDB: its password is not loaded";
        $this._use.couchdb = $false;
      }
      if ($this._use.etcd -and -not $this._envPassword("ETCD_PASSWORD")) {
        Write-Host "Skipping etcd: its password is not loaded";
        $this._use.etcd = $false;
      }
    }
  }


  [Boolean] _hasCli($name) {
    if ($this._isTest) { return $false; }
    Get-Command $name -ErrorAction SilentlyContinue;
    return $?;
  }


  [Boolean] _isAppStatusInstalled($appName) {
    if ($this._isTest) { return $false; }
    & winget list $appName;
    return ($LASTEXITCODE -eq 0);
  }


  [String] _path([array] $pathList) {
    return $this._pathIntrinsics.GetUnresolvedProviderPathFromPSPath(
      [io.path]::combine([string[]]$pathList));
  }


  _installApp($appName) {
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      return;
    }
    Write-Host "Installing $appName"
    & winget install --silent $appName;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
  }


  # Winget refuses to install portable apps in user scope when elevated
  _installMachineApp($appName) {
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      return;
    }
    Write-Host "Installing $appName for all users"
    & winget install --silent --scope machine $appName;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
  }


  _installAppWithVer($appName, $ver) {
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      return;
    }
    Write-Host "Installing $appName, version $ver"
    & winget install --silent $appName --version $ver;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
  }


  _installAppFromManifest($appName) {
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      return;
    }
    $manifestPath = $this._path(@(
      $this._cfgDir,
      "winget",
      "manifests",
      $appName
    ));
    Write-Host "Installing $appName from $manifestPath"
    & winget install --silent --manifest $manifestPath;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
  }


  _uninstallApp($appName) {
    if ($this._isTest) { return; }
    if (-not $this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already uninstalled";
      return;
    }
    Write-Host "Uninstalling $appName"
    & winget uninstall --silent $appName;
    # There is no reason to check error code since uninstallers tend to
    # show error codes upon successfull uninstall
  }


  # For installers that add something to PATH (requires terminal restart)
  _installBinApp($appName, $binPath) {
    $this._installBinAppWithVer($appName, $binPath, $null);
  }

  _installBinAppWithVer($appName, $binPath, $ver) {
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      if (-not $env:PATH.Contains($binPath)) {
        $env:PATH = "${env:PATH};$binPath";
      }
      return;
    }
    if ($ver) {
      Write-Host "Installing $appName with binary in path, version $ver"
      & winget install --silent $appName --version $ver --no-upgrade --exact;
    }
    else {
      Write-Host "Installing $appName with binary in path"
      & winget install --silent $appName;
    }
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
    if (-not $env:PATH.Contains($binPath)) {
      $env:PATH = "${env:PATH};$binPath";
    }
    $this._addToPath($binPath);
  }


  # For installers that require install location to be specified
  _installLocationApp($appName, $binSubpath) {
    $location = $this._path(@("~", "apps", $appName));
    $binPath = $this._path(@($location, $binSubpath));
    if ($this._isTest) { return; }
    if ($this._isAppStatusInstalled($appName)) {
      Write-Host "$appName is already installed";
      if (-not $env:PATH.Contains($binPath)) {
        $env:PATH = "${env:PATH};$binPath";
      }
      return;
    }
    Write-Host "Installing $appName into $location"
    & winget install --silent --location $location $appName;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install $appName" }
    if (-not $env:PATH.Contains($binPath)) {
      $env:PATH = "${env:PATH};$binPath";
    }
    $this._addToPath($binPath);
  }


  _installPowershellModule($moduleName) {
    Write-Host "Installing $moduleName";
    if ($this._isTest) { return; }
    if (Get-InstalledModule | Where-Object Name -eq $moduleName) { return; }
    Install-Module $moduleName -Scope CurrentUser;
    if (-not $?) { throw "Failed" }
  }


  _installWsl() {
    Write-Host "Installing WSL";
    if ($this._isTest) { return; }

    & wsl --status;
    if ($LASTEXITCODE -eq 0) {
      if (Test-Path -Path "\\wsl$\Ubuntu") {
        Write-Host "WSL is already installed";
        $wslSshDir = "\\wsl$\Ubuntu\home\user\.ssh"
        if (Test-Path -Path "$wslSshDir" ) {
          Write-Host "Keys are already copied to WSL"
          return;
        }
        else {
          Write-Host "Creating wsl://~/.ssh";
          New-Dir -Path "$wslSshDir";
          Write-Host "Copying keys to wsl://~/.ssh";
          $srcPath = $this._path(@("~", ".ssh", "id_rsa"))
          Copy-Item -Path "$srcPath" -Destination "$wslSshDir" -Force;
          $srcPath = $this._path(@("~", ".ssh", "id_rsa.pub"))
          Copy-Item -Path "$srcPath" -Destination "$wslSshDir" -Force;
          & wsl chmod 600 ~/.ssh/id_rsa
          return;
        }
      }
      else {
        # Need to be install two times: before and after reboot
        Write-Host "Installing WSL. Create a 'user' user with a password";
        Start-Process wsl -ArgumentList "--install" -Wait;
        return;
      }
    }
    else {
      Start-Process wsl -ArgumentList "--install" -Wait;
      return;
    }
  }


  _getFilesFromGit() {
    if ($this._isTest) { return; }
    $sshUri = "git@github.com:grigoryvp/dotfiles.git";
    $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
    $sshUploaded = Test-Path -Path "$markerPath";
    $gitCfgFile = $this._path(@($this._cfgDir, ".git", "config"));
    if (Test-Path -Path "$gitCfgFile") {
      $gitCfg = Get-Content "$gitCfgFile" | Out-String;
      if ($gitCfg.Contains("git@github.com")) {
        Write-Host "dotfiles already cloned via ssh";
        return;
      }
      if (-not $sshUploaded) {
        Write-Host "dotfiles already cloned via https";
        return;
      }
      # Remote is switched instead of recloning: a fresh clone would lose
      # local changes in the config dir
      Write-Host "Switching dotfiles remote to ssh";
      & git -C "$($this._cfgDir)" remote set-url origin "$sshUri";
      if ($LASTEXITCODE -ne 0) { throw "Failed to switch dotfiles remote" }
      return;
    }

    # Have keys to clone with SSH?
    if ($sshUploaded) {
      $uri = $sshUri;
    }
    else {
      $uri = "https://github.com/grigoryvp/dotfiles.git";
    }

    $tmpDirName = $this._path(@("~", "dotfiles-tmp"));
    if (Test-Path -Path "$tmpDirName") {
      Write-Host "Removing existing temp dir $tmpDirName"
      Remove-Item "$tmpDirName" -Recurse -Force;
    }
    # May hang: https://gitlab.com/gitlab-org/gitlab/-/issues/499350
    Write-Host "git clone $uri $tmpDirName";
    & git clone --quiet "$uri" "$tmpDirName";
    # The current dir is removed below
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone dotfiles" }
    # Replace HTTP git config with SSH one, if any.
    Write-Host "Removing current dir $($this._cfgDir)"
    Remove-Item "$($this._cfgDir)" -Recurse -Force;
    Write-Host "Recreating config dir $($this._cfgDir)"
    New-Dir -Path $this._cfgDir;
    Write-Host "Moving files $tmpDirName => $($this._cfgDir)";
    Move-Item -Force "$tmpDirName/*" "$($this._cfgDir)";
    Write-Host "Removing temp dir $tmpDirName";
    Remove-Item "$tmpDirName" -Recurse -Force;
  }


  _generateSshKey() {
    if ($this._isTest) { return; }
    if (Test-Path -Path $this._path(@("~", ".ssh", "id_rsa"))) {
      Write-Host "ssh key already generated";
      return;
    }
    $sshDir = $this._path(@("~", ".ssh"));
    if (-not (Test-Path -Path "$sshDir" )) {
      Write-Host "Creating ~/.ssh";
      New-Dir -Path "$sshDir";
    }
    Write-Host "Generating ssh key";
    Start-Process ssh-keygen -ArgumentList '-N "" -f .ssh/id_rsa' -Wait;
  }


  _setPowerOptions() {
    if ($this._isTest) { return; }
    Write-Host "Setting power policy";
    powercfg -change -monitor-timeout-ac 120;
    powercfg -change -monitor-timeout-dc 120;
    powercfg -change -disk-timeout-ac 0;
    powercfg -change -disk-timeout-dc 0;
    powercfg -change -standby-timeout-ac 0;
    powercfg -change -standby-timeout-dc 0;
    powercfg -change -hibernate-timeout-ac 0;
    powercfg -change -hibernate-timeout-dc 0;
    #  Set 'plugged in' cooling policy to 'active'
    powercfg -setacvalueindex scheme_current 54533251-82be-4824-96c1-47b60b740d00 94d3a615-a899-4ac5-ae2b-e4d8f634367f 1
    #  Set 'on battery' cooling policy to 'active'
    #! If set to 'passive' will downclock cpu to minimum, unusable
    powercfg -setdcvalueindex scheme_current 54533251-82be-4824-96c1-47b60b740d00 94d3a615-a899-4ac5-ae2b-e4d8f634367f 1
  }


  _setDebounceOptions() {
    if ($this._isTest) { return; }
    Write-Host "Setting touchpad debounce options";

    $argmap = @{
      Path = "HKCU:\Control Panel\Accessibility\Keyboard Response"
      PropertyType = "String"
      Force = $true
    }

    # Ms before key is repeated
    $argmap.Name = 'AutoRepeatDelay';
    $argmap.Value = '300';
    New-ItemProperty @argmap;

    # Less is faster
    $argmap.Name = 'AutoRepeatRate';
    $argmap.Value = '30';
    New-ItemProperty @argmap;

    #  Milliseconds to supres bounce (with 30ms it RARELY bounces).
    #! On some laptops like Dell 5490 setting this value will result in fast
    #  double presses not handled.
    $argmap.Name = 'BounceTime';
    $argmap.Value = '35';
    New-ItemProperty @argmap;

    # Milliseconds to wait before accepting a keystroke
    $argmap.Name = 'DelayBeforeAcceptance';
    $argmap.Value = '0';
    New-ItemProperty @argmap;

    # Bit Flags:
    # 00000001 On
    # 00000010 Available
    # 00000100 Use shortcut
    # 00001000 Confirm activation
    # 00010000 Activation sound
    # 00100000 Show status
    # 01000000 Key click
    $argmap.Name = 'Flags';
    $argmap.Value = '1';
    New-ItemProperty @argmap;
  }


  [Boolean] _needMapCapsToF24() {
    if ($this._isTest) { return $false; }
    $val = Get-ItemProperty `
      -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Keyboard Layout" `
      -Name "Scancode Map" `
      -ErrorAction SilentlyContinue;
    if ($val) {
      $len = $val.'Scancode Map'.Length;
      # Already set?
      if ($len -eq 20) { return $false; }
    }
    return $true;
  }


  # Modern standby is not working on most Asus laptops,
  # https://tinyurl.com/3k52vbfh
  _disableModernStandby() {
    Write-Host "disabling modern standby";
    New-ItemProperty `
      -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Power" `
      -Name "PlatformAoAcOverride" `
      -PropertyType "DWord" `
      -Value 0 `
      -Force
  }


  # Remapped via RandyRants.SharpKeys
  _mapKeyboard() {
    if (-not $this._needMapCapsToF24()) {
      Write-Host "caps already mapped to F24";
      return;
    }

    Write-Host "remapping keyboard";
    # caps to F24 (m1)
    # esc to alt (alt availability for left-hand keypad gaming)
    # left alt to esc (m2 and left-hand keypad gaming)
    # right alt for enter (m3, enter key for login screen and w/o ahk)
    # tab to lctrl (ahk changes single key back to tab)
    # enter to rctrl (autohotkey change single key back to enter)
    # left ctrl to left win for left-hand keypad gaming (no win key)
    $val = ([byte[]](
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x08, 0x00, 0x00, 0x00, 0x6F, 0x00, 0x3A, 0x00,
        0x1D, 0xE0, 0x1C, 0x00, 0x38, 0x00, 0x01, 0x00,
        0x01, 0x00, 0x38, 0x00, 0x5B, 0xE0, 0x1D, 0x00,
        0x1C, 0x00, 0x38, 0xE0, 0x1D, 0x00, 0x0F, 0x00,
        0x00, 0x00, 0x00, 0x00
    ));
    New-ItemProperty `
      -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Keyboard Layout" `
      -Name "Scancode Map" `
      -PropertyType "Binary" `
      -Value $val `
      -Force
  }


  _setTouchpadOptions() {
    if ($this._isTest) { return; }
    $root = "HKCU:\Software\Microsoft\Windows\CurrentVersion";
    $uri = "$root\PrecisionTouchPad";
    $propName = "AAPThreshold";
    $prop = Get-ItemProperty $uri -Name $propName;
    if ($prop) {
      $val = $prop.AAPThreshold;
      if ($val -eq 0) { return; }
    }
    # Requires reboot.
    Set-ItemProperty $uri -Name $propName -Type Dword -Value 0;
  }


  _setInputMethodOptions() {
    if ($this._isTest) { return; }
    $current = & pwsh -Command Get-WinUserLanguageList | Out-String;
    if (-not $current.Contains("Russian")) {
      Write-Host "Adding Russian language";
      $cmd = '' +
        '$list = Get-WinUserLanguageList;' +
        '$list.Add("ru");' +
        'Set-WinUserLanguageList -Force $list;';
      & pwsh -Command $cmd;
    }
    if (-not $current.Contains("Japanese")) {
      Write-Host "Adding Japanese language";
      $cmd = '' +
        '$list = Get-WinUserLanguageList;' +
        '$list.Add("ja");' +
        'Set-WinUserLanguageList -Force $list;';
      & pwsh -Command $cmd;
    }
  }


  [String] _attrFromKeepass($record, $attr) {
    #! keepassxc-cli displays the "enter password" promt into stderr and
    #  powershell throws the NativeCommandError exception if program output
    #  to stderr (redirect does not help).
    $ErrorActionPreference = "SilentlyContinue";
    # -s to show protected attribute (password) as clear text.
    $ret = $this._pass |
      & keepassxc-cli show -s $this._keepassdb $record --attributes $attr 2>$null;
    $code = $LASTEXITCODE;
    $ErrorActionPreference = "Stop";
    if ($code -ne 0) {
      throw "Wrong KeePass password or no '$attr' in the '$record' entry";
    }
    return $ret;
  }


  _unlockKeepass() {
    if ($this._pass) { return; }
    $pass = Read-Host -AsSecureString -Prompt "Enter password"

    $ptr = [Security.SecureStringMarshal]::SecureStringToCoTaskMemAnsi($pass);
    $pass = [Runtime.InteropServices.Marshal]::PtrToStringAnsi($ptr);
    $this._pass = $pass;
    $this._keepassdb = $this._path(@($this._cfgDir, "auth/passwords.kdbx"));
  }


  _askForCredentials() {
    $this._unlockKeepass();

    $this._github.user = $this._attrFromKeepass("github", "username");
    $this._github.pass = $this._attrFromKeepass("github", "password");
    $this._github.token = $this._attrFromKeepass("github", "auto-cfg-token");

    $this._mqtt.url = $this._attrFromKeepass("hivemq", "login_url");
    $this._mqtt.user = $this._attrFromKeepass("hivemq", "login_user");
    $this._mqtt.pass = $this._attrFromKeepass("hivemq", "login_pass");

    $record = "vk.gvp-url-shortener";
    $this._vk.cc_token = $this._attrFromKeepass($record, "token");
  }


  [String] _envPassword($name) {
    $envFile = $this._path(@("~", ".env"));
    if (-not (Test-Path -Path "$envFile")) { return ""; }
    $match = Select-String -Path "$envFile" `
      -Pattern "^export $name=(.*)$" | Select-Object -First 1;
    if (-not $match) { return ""; }
    return $match.Matches[0].Groups[1].Value;
  }


  # For passwords that are the same on all computers
  _writeEnvPassword($name, $record) {
    if ($this._isTest) { return; }
    if ($this._envPassword($name)) { return; }
    $this._unlockKeepass();
    $pass = $this._attrFromKeepass($record, "password");
    # Goes unquoted into ~/.env, the CouchDB config and replication URLs
    if ($pass -notmatch '^[A-Za-z0-9._-]+$') {
      throw "$record password is empty or has characters other than A-Za-z0-9._-";
    }
    # Not Add-Content: couchdb-sync.sh would read CR as a part of the password
    [IO.File]::AppendAllText(
      $this._path(@("~", ".env")), "export $name=$pass`n");
  }


  # Not in winget. Only listens on localhost, Tailscale itself forwards the
  # tailnet port, so no firewall rule is needed.
  _configureCouchdb() {
    if ($this._isTest) { return; }
    $name = "Apache CouchDB";
    # CouchDB does not support spaces in its path
    $dir = "C:\CouchDB";
    $pass = $this._envPassword("COUCHDB_PASSWORD");

    if (-not (Get-Service -Name $name -ErrorAction SilentlyContinue)) {
      # The installer keeps an existing file with this name, so the password
      # stays out of its command line. CouchDB writes the hash back into it.
      $iniDir = $this._path(@($dir, "etc", "local.d"));
      $ini = $this._path(@($iniDir, "10-admins.ini"));
      if (-not (Test-Path -Path "$ini")) {
        New-Dir -Path "$iniDir";
        $content = "[couchdb]`nsingle_node = true`n`n";
        $content += "[chttpd]`nbind_address = 127.0.0.1`n`n";
        $content += "[log]`nlevel = warning`n`n";
        $content += "[admins]`nadmin = $pass`n";
        [IO.File]::WriteAllText($ini, $content);
      }

      # Linked from couchdb.apache.org, which has no Windows builds itself
      $ver = "3.5.4-2";
      $hash = "4655C2917D3F4E9A97F6FCCA1584E89AB9D03008E464135FE3E7C594EDC09E14";
      $url = "https://couchdb.neighbourhood.ie/downloads/$ver/win";
      $msi = $this._path(@($env:TEMP, "apache-couchdb-$ver.msi"));
      Write-Host "Installing CouchDB $ver";
      Invoke-WebRequest "$url/apache-couchdb-$ver.msi" -OutFile $msi;
      if ((Get-FileHash $msi -Algorithm SHA256).Hash -ne $hash) {
        throw "Wrong checksum of $msi";
      }
      $argList = "/i `"$msi`" /quiet /norestart APPLICATIONFOLDER=$dir";
      $ret = Start-Process msiexec -ArgumentList $argList -Wait -PassThru;
      # 3010: success, reboot required
      if ($ret.ExitCode -notin @(0, 3010)) {
        throw "Failed to install CouchDB: $($ret.ExitCode)";
      }
      Remove-Item $msi;

      # Not INSTALLSERVICE of the installer: it starts the service before the
      # epmd address is set, and epmd of Erlang listens on all interfaces
      $nssm = $this._path(@($dir, "bin", "nssm.exe"));
      $log = $this._path(@($dir, "couchdb.log"));
      & $nssm install $name $this._path(@($dir, "bin", "couchdb.cmd"));
      if ($LASTEXITCODE -ne 0) { throw "Failed to create CouchDB service" }
      & $nssm set $name AppEnvironmentExtra "ERL_EPMD_ADDRESS=127.0.0.1";
      & $nssm set $name AppStdout $log;
      & $nssm set $name AppStderr $log;
    }

    Start-Service -Name $name;
    $bytes = [System.Text.Encoding]::ASCII.GetBytes("admin:$pass");
    $creds = [System.Convert]::ToBase64String($bytes);
    $argmap = @{
      Uri = "http://127.0.0.1:5984/_all_dbs"
      Headers = @{Authorization = "Basic $creds";}
      TimeoutSec = 2
    }
    $ready = $false;
    for ($i = 0; $i -lt 150; $i++) {
      try {
        Invoke-RestMethod @argmap;
        $ready = $true;
        break;
      }
      catch { Start-Sleep -Milliseconds 200; }
    }
    if (-not $ready) {
      throw "CouchDB did not start or rejects the password from ~/.env, " +
        "see $dir\couchdb.log";
    }

    Write-Host "CouchDB configured";
  }


  # Interactive
  _loginTailscale() {
    if ($this._isTest) { return; }
    while ($true) {
      & tailscale status;
      if ($LASTEXITCODE -eq 0) { break; }
      $this._prompt("Log in to Tailscale via its tray icon, then press any key");
    }
  }


  # Forwards tailnet ports to the same ports on localhost
  _serveTcp($name, [array] $ports) {
    if ($this._isTest) { return; }
    foreach ($port in $ports) {
      # Kept by Tailscale across restarts
      & tailscale serve --bg --tcp $port "tcp://127.0.0.1:$port";
      if ($LASTEXITCODE -ne 0) { throw "Failed to serve $name via Tailscale" }
    }
    Write-Host "$name served via Tailscale";
  }


  # Runs a script from the config dir every minute, unless it is still
  # running, with the shell and curl of Git for Windows
  _registerShTask($name, $file, $scriptArgs, $log, [TimeSpan] $timeLimit) {
    # Git for Windows checks out CRLF until git-cfg.toml is in use
    $script = $this._path(@($this._cfgDir, $file));
    $text = [IO.File]::ReadAllText($script);
    if ($text.Contains("`r")) {
      [IO.File]::WriteAllText($script, $text.Replace("`r", ""));
    }

    $cmd = "sh ~/dotfiles/$file $scriptArgs >> ~/AppData/Local/$log 2>&1";
    $argmap = @{
      Execute = $this._path(@($env:ProgramFiles, "Git", "bin", "sh.exe"))
      Argument = "-c `"$cmd`""
    }
    $action = New-ScheduledTaskAction @argmap;
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
      -RepetitionInterval (New-TimeSpan -Minutes 1);
    # S4U runs outside of the desktop session, otherwise a console window
    # would pop up every minute
    $principal = New-ScheduledTaskPrincipal `
      -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U;
    $settings = New-ScheduledTaskSettingsSet `
      -MultipleInstances IgnoreNew `
      -ExecutionTimeLimit $timeLimit `
      -AllowStartIfOnBatteries `
      -DontStopIfGoingOnBatteries;
    Register-ScheduledTask -TaskName $name -Action $action `
      -Trigger $trigger -Principal $principal -Settings $settings -Force;
  }


  _configureCouchdbSync() {
    if ($this._isTest) { return; }
    $this._registerShTask("couchdb-sync", "couchdb-sync.sh", "",
      "couchdb-sync.log", (New-TimeSpan -Minutes 10));
    Write-Host "CouchDB sync configured";
  }


  # Two tasks: etcd itself, which has no config and exits until the device is
  # in a cluster, and the sync, which joins the cluster and writes the config.
  # See specs/etcd-sync.spec.md
  _configureEtcd() {
    if ($this._isTest) { return; }
    # Left empty by hand on computers that should not lead the cluster
    $envFile = $this._path(@("~", ".env"));
    $text = [IO.File]::ReadAllText($envFile);
    if ($text -notmatch "(?m)^export IS_ETCD_LEADER=") {
      $line = "export IS_ETCD_LEADER=1`n";
      # A file edited by hand may have no line end
      if ($text -and -not $text.EndsWith("`n")) { $line = "`n$line"; }
      [IO.File]::AppendAllText($envFile, $line);
    }
    $this._registerShTask("etcd", "etcd-sync.sh", "run",
      "etcd.log", [TimeSpan]::Zero);
    $this._registerShTask("etcd-sync", "etcd-sync.sh", "",
      "etcd-sync.log", (New-TimeSpan -Minutes 10));
    Write-Host "etcd configured, joins the cluster in background, see",
      "$env:LOCALAPPDATA\etcd-sync.log";
  }


  # Tells how to create a cluster if there is none
  _checkEtcd() {
    # Winget changes the user PATH, but not the one of this session
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User");
    $env:PATH = "${env:PATH};$userPath";
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8;
    $sh = $this._path(@($env:ProgramFiles, "Git", "bin", "sh.exe"));
    # Output of a command is not shown from a method otherwise
    & $sh -c "sh ~/dotfiles/etcd-sync.sh check" | Out-Host;
  }


  # One scheduled task for the tasks of ~/dotfiles/tools and ~/tools, which are
  # found at each run. See tools/specs/periodic.md
  _configurePeriodic() {
    if ($this._isTest) { return; }
    $name = "periodic";
    $script = $this._path(@($this._cfgDir, "tools", "periodic.ps1"));
    # Windows PowerShell: the path of pwsh depends on how it was installed
    $argmap = @{
      Execute = $this._path(@($env:SystemRoot, "System32",
        "WindowsPowerShell", "v1.0", "powershell.exe"))
      Argument = "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
    }
    $action = New-ScheduledTaskAction @argmap;
    # From midnight to start at the beginning of each hour
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date `
      -RepetitionInterval (New-TimeSpan -Hours 1);
    # S4U runs outside of the desktop session, without a console window
    $principal = New-ScheduledTaskPrincipal `
      -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U;
    $settings = New-ScheduledTaskSettingsSet `
      -MultipleInstances IgnoreNew `
      -ExecutionTimeLimit (New-TimeSpan -Minutes 55) `
      -StartWhenAvailable `
      -AllowStartIfOnBatteries `
      -DontStopIfGoingOnBatteries;
    Register-ScheduledTask -TaskName $name -Action $action `
      -Trigger $trigger -Principal $principal -Settings $settings -Force;
    Start-ScheduledTask -TaskName $name;
    Write-Host "Periodic tasks configured, see $env:LOCALAPPDATA\periodic.log";
  }


  # See tools/specs/screen_mcp.md
  _configureScreenMcp() {
    if ($this._isTest) { return; }
    $name = "screen-mcp";
    # A running program locks its files
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue;
    # Stopping the task kills only uvw, the rest keeps the port and the files
    Get-CimInstance Win32_Process | Where-Object {
      $_.CommandLine -like "*\.venv\Scripts\$name.exe*"
    } | ForEach-Object {
      Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue;
      Wait-Process -Id $_.ProcessId -Timeout 20 -ErrorAction SilentlyContinue;
    }
    # Winget adds Links to the machine PATH, but not to this session
    $links = $this._path(@($env:ProgramFiles, "WinGet", "Links"));
    $env:PATH = "${env:PATH};$links";
    $uv = (Get-Command "uv.exe").Source;
    $project = $this._path(@($this._cfgDir, "tools"));
    & $uv sync --project $project --locked --no-dev;
    if ($LASTEXITCODE -ne 0) { throw "Failed to install tools" }

    # uvw is uv without a console window
    $argmap = @{
      Execute = (Get-Command "uvw.exe").Source
      Argument = "run --project `"$project`" --locked --no-dev $name"
    }
    $action = New-ScheduledTaskAction @argmap;
    # Repeated start does nothing while the program runs, so this is both the
    # start at logon and the restart after a crash
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
      -RepetitionInterval (New-TimeSpan -Minutes 1);
    # Only the desktop session has a screen to capture
    $principal = New-ScheduledTaskPrincipal `
      -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive;
    $settings = New-ScheduledTaskSettingsSet `
      -MultipleInstances IgnoreNew `
      -ExecutionTimeLimit 0 `
      -AllowStartIfOnBatteries `
      -DontStopIfGoingOnBatteries;
    Register-ScheduledTask -TaskName $name -Action $action `
      -Trigger $trigger -Principal $principal -Settings $settings -Force;
    Start-ScheduledTask -TaskName $name;

    $argmap = @{
      Uri = "http://127.0.0.1:3051/mcp"
      TimeoutSec = 2
      SkipHttpErrorCheck = $true
    }
    $ready = $false;
    for ($i = 0; $i -lt 150; $i++) {
      try {
        # Refuses requests without the token
        $ready = (Invoke-WebRequest @argmap).StatusCode -eq 401;
        if ($ready) { break; }
      }
      catch {}
      Start-Sleep -Milliseconds 200;
    }
    if (-not $ready) {
      throw "$name did not start, run 'uv run --project $project $name'";
    }
    # Kept by Tailscale across restarts
    & tailscale serve --bg --tcp 3051 tcp://127.0.0.1:3051;
    if ($LASTEXITCODE -ne 0) { throw "Failed to serve $name via Tailscale" }
    Write-Host "$name configured";
  }


  _uploadSshKey() {
    $marker = ".uploaded_to_github";
    if (Test-Path -Path $this._path(@("~", ".ssh", "$marker"))) { return; }

    $pair = "$($this._github.user):$($this._github.token)";
    $bytes = [System.Text.Encoding]::ASCII.GetBytes($pair);
    $creds = [System.Convert]::ToBase64String($bytes)
    $headers = @{Authorization = "Basic $creds";}
    $body = ConvertTo-Json @{
      title = "box key $(Get-Date)";
      key = (Get-Content "~/.ssh/id_rsa.pub" | Out-String);
    }
    $url = "https://api.github.com/user/keys"
    if (-not $this._isTest) {
      try {
        Invoke-WebRequest -Method 'POST' -Headers $headers -Body $body $url;
      }
      catch {
        if ($_.Exception.Response.StatusCode -eq 422) {
          Write-Host "ssh key already added to GitHub";
        }
        elseif ($_.Exception.Response.StatusCode -eq 401) {
          # TODO: try to upload via auth token.
          Write-Host "Failed to add key to GitHub";
          Write-Host "Upload manually and touch .ssh/${marker}";
          Write-Host "Login: '$($this._github.user)'";
          Write-Host "Pass: '$($this._github.pass)'";
          Write-Host "REBOOT IF FIRST INSTALL (to correctly install WSL)";
          throw "Failed";
        }
        else {
          throw "Failed $($_.Exception)";
        }
      }
      New-File -Path "~/.ssh" -Name $marker;
    }
  }


  _prompt($msg) {
    if ($this._isTest) { return; }
    Write-Host -NoNewLine $msg;
    [System.Console]::ReadKey("NoEcho,IncludeKeyDown");
    Write-Host "";
  }


  _registerAutohotkeyStartup() {
    if ($this._isTest) { return; }

    $name = "autohotkey";
  
    $argmap = @{
      Execute = $this._path(@(
        "~", "apps", "AutoHotkey.AutoHotkey", "v2", "autohotkey.exe"))
      Argument = $this._path(@($this._cfgDir, "keyboard.ahk"))
    }
    $action = New-ScheduledTaskAction @argmap;
    $trigger = New-ScheduledTaskTrigger -AtLogOn;
    # Delay for a few seconds, otherwise Windows will not display tray icon
    $trigger.Delay = 'PT10S'

    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue;
    if (-not $task) {
      Write-Host "Creating new AutoHotkey scheduled task";
      Register-ScheduledTask -TaskName $name `
        -Action $action -Trigger $trigger -RunLevel Highest;
    }
    else {
      Write-Host "Modifying existing AutoHotkey scheduled task";
    }

    Set-ScheduledTask -TaskName $name -Action $action;

    Set-ScheduledTask -TaskName $name -Trigger $trigger;

    $settings = New-ScheduledTaskSettingsSet `
      -ExecutionTimeLimit 0 `
      -AllowStartIfOnBatteries `
      -DontStopIfGoingOnBatteries;
    Set-ScheduledTask -TaskName $name -Settings $settings;
  }


  [Boolean] _needInstallFonst() {
    $path = $this._path(@("~", "apps", "nerd-fonts"));
    if (Test-Path -Path $path) { return $false; }
    return $true;
  }


  _installFonts() {
    if (-not $this._needInstallFonst()) {
      Write-Host "Fonts are already installed";
      return;
    }

    $path = $this._path(@("~", "apps", "nerd-fonts"));
    $uri = "https://github.com/ryanoasis/nerd-fonts.git";
    $fontName = "JetBrainsMono";
    Write-Host "Cloning nerd-fonts into $path";
    & git clone --quiet --depth 1 --filter=blob:none --sparse $uri $path;
    Push-Location $path;
    Write-Host "Checking out files for $fontName";
    & git sparse-checkout add "patched-fonts/$fontName";
    Write-Host "Installing $fontName";
    & "./install.ps1" $fontName;
    Pop-Location;
  }


  _getXiWindows() {
    if ($this._isTest) { return; }
    $uri = "git@github.com:grigoryvp/xi.git";
    $dstDir = $this._path(@("~", "xi"));
    if (Test-Path -Path "$dstDir") {
      Write-Host "xi already cloned";
      return;
    }
    $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
    if (-not (Test-Path -Path "$markerPath")) {
      Write-Host "Not cloning xi since ssh keys are not uploaded";
      return;
    }
    Write-Host "cloning xi into $dstDir";
    & git clone $uri $dstDir;
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone xi" }
  }


  _getTools() {
    if ($this._isTest) { return; }
    $dstDir = $this._path(@("~", "tools"));
    if (Test-Path -Path "$dstDir") {
      Write-Host "tools already cloned";
      return;
    }
    $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
    if (-not (Test-Path -Path "$markerPath")) {
      Write-Host "Not cloning tools since ssh keys are not uploaded";
      return;
    }
    Write-Host "cloning tools into $dstDir";
    & git clone "git@github.com:grigoryvp/tools.git" $dstDir;
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone tools" }
  }


  _getAgents() {
    if ($this._isTest) { return; }
    $dstDir = $this._path(@("~", "agents"));
    if (Test-Path -Path "$dstDir") {
      Write-Host "agents already cloned";
      return;
    }
    $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
    if (-not (Test-Path -Path "$markerPath")) {
      Write-Host "Not cloning agents since ssh keys are not uploaded";
      return;
    }
    Write-Host "cloning agents into $dstDir";
    & git clone "git@github.com:grigoryvp/agents.git" $dstDir;
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone agents" }
  }


  # Skill Manager sources (specs/sm.spec.md)
  _getSkills() {
    if ($this._isTest) { return; }
    $markerPath = $this._path(@("~", ".ssh", ".uploaded_to_github"));
    if (-not (Test-Path -Path "$markerPath")) {
      Write-Host "Not cloning skills since ssh keys are not uploaded";
      return;
    }
    $skillsDir = $this._path(@("~", "skills"));
    if (-not (Test-Path -Path "$skillsDir")) {
      New-Dir -Path "$skillsDir";
    }
    $repos = [ordered]@{
      "public-skills" = "skills";
      "private-skills" = "private-skills";
    };
    foreach ($name in $repos.Keys) {
      $dstDir = $this._path(@($skillsDir, $name));
      if (Test-Path -Path "$dstDir") {
        Write-Host "$name already cloned";
        continue;
      }
      Write-Host "cloning $name into $dstDir";
      & git clone "git@github.com:grigoryvp/$($repos[$name]).git" $dstDir;
      if ($LASTEXITCODE -ne 0) { throw "Failed to clone $name" }
    }
  }


  # Not used since VSCode always opens host dir even if remoting WSL.
  _getXiWSL() {
    if ($this._isTest) { return; }
    $dstDir = "\\wsl$\Ubuntu\home\user\xi"
    if (Test-Path -Path "$dstDir") {
      Write-Host "xi already cloned";
      return;
    }
    Write-Host "cloning xi into $dstDir";
    $uri = "git@github.com:grigoryvp/xi.git";
    & wsl git clone $uri $dstDir;
    if ($LASTEXITCODE -ne 0) { throw "Failed" }
  }


  _installVscodeExt($extId) {
    $extList = @(& code --list-extensions);
    if (-not $extList.Contains($extId)) {
      & code --install-extension "$extId";
      if ($LASTEXITCODE -ne 0) { throw "Failed to install $extId" }
    }
  }


  _configureVscode() {
    if ($this._isTest) { return; }
    $dstDir = $this._path(@($env:APPDATA, "Code", "User"));
    if (-not (Test-Path -Path "$dstDir")) {
      # Not created during install, only on first UI start.
      New-Dir -Path "$dstDir";
    }

    # Use softlinks since VSCode rewrites hardlinks:
    # https://github.com/microsoft/vscode/issues/194856

    $srcPath = $this._path(@($this._cfgDir, "vscode_settings.json"));
    $name = "settings.json"
    Write-Host "Creating softlink $srcPath => $dstDir\$name";
    New-Softlink -Path "$dstDir" -Name $name -Value "$srcPath";

    $srcPath = $this._path(@($this._cfgDir, "vscode_keybindings.json"));
    $name = "keybindings.json"
    Write-Host "Creating softlink $srcPath => $dstDir\$name";
    New-SoftLink -Path "$dstDir" -Name $name -Value "$srcPath";

    $srcPath = $this._path(@($this._cfgDir, "vscode_tasks.json"));
    $name = "tasks.json"
    Write-Host "Creating softlink $srcPath => $dstDir\$name";
    New-SoftLink -Path "$dstDir" -Name $name -Value "$srcPath";

    $srcPath = $this._path(@($this._cfgDir, "vscode_snippets/"));
    $dstPath = $this._path(@($dstDir, "vscode_snippets/"));
    $name = "vscode_snippets/"
    if (Test-Path -Path "$dstPath") {
        Remove-Item "$dstPath" -Recurse -Force;
    }
    Write-Host "Creating dir softlink $srcPath => $dstDir\$name";
    New-Softlink -Path "$dstDir" -Name $name -Value "$srcPath";

    $this._installVscodeExt("grigoryvp.language-xi");
    $this._installVscodeExt("grigoryvp.memory-theme");
    $this._installVscodeExt("grigoryvp.goto-link-provider");
    $this._installVscodeExt("grigoryvp.markdown-inline-fence");
    $this._installVscodeExt("grigoryvp.markdown-python-repl-syntax");
    $this._installVscodeExt("grigoryvp.markdown-pandoc-rawattr");
    $this._installVscodeExt("vscodevim.vim");
    $this._installVscodeExt("EditorConfig.EditorConfig");
    $this._installVscodeExt("esbenp.prettier-vscode");
    $this._installVscodeExt("formulahendry.auto-close-tag");
    $this._installVscodeExt("dnut.rewrap-revived");
    $this._installVscodeExt("streetsidesoftware.code-spell-checker");
    $this._installVscodeExt("streetsidesoftware.code-spell-checker-russian");
    $this._installVscodeExt("mark-wiemer.vscode-autohotkey-plus-plus");
    $this._installVscodeExt("charliermarsh.ruff");
    $this._installVscodeExt("harrydowning.yaml-embedded-languages");

    $docCfgDir = $this._path(@("~", "Documents", ".vscode"));
    if (-not (Test-Path -Path "$docCfgDir")) {
      New-Dir -Path "$docCfgDir";
    }

    $content = @'
      {
        "files.exclude": {
          "My Music/": true,
          "My Pictures/": true,
          "My Videos/": true,
          "My Games/": true,
          "Sound Recordings/": true,
          "Diablo IV/": true,
          "PowerShell": true,
          "WindowsPowerShell": true,
          "desktop.ini": true,
          ".vscode/": true
        }
      }
'@;

    New-File -Path $docCfgDir -Name "settings.json" -Value "$content";

    ##  Exclude from 'ls'.
    $(Get-Item -Force $docCfgDir).Attributes = 'Hidden';
  }


  _configureLsd() {
    if ($this._isTest) { return; }
    $dstDir = $this._path(@($env:APPDATA, "lsd"));
    if (-not (Test-Path -Path "$dstDir")) {
      New-Dir -Path "$dstDir";
    }
    $srcPath = $this._path(@($this._cfgDir, "lsd.config.yaml"));
    New-Hardlink -Path "$dstDir" -Name "config.yaml" -Value "$srcPath";
  }


  _configureFlameshot() {
    if ($this._isTest) { return; }
    # Unlike flameshot.exe, PowerShell waits for it to exit
    $cli = $this._path(@(
      $env:ProgramFiles, "Flameshot", "bin", "flameshot-cli.exe"));
    # Hiding the tray icon leaves the daemon running: capture is started by
    # the "flameshot gui" command
    & $cli config --autostart true --trayicon false;
    # Flameshot rejects a save path that does not exist and falls back to its
    # default, so the directory is created first
    $saveDir = $this._path(@("~", "Screenshots"));
    New-Dir -Path "$saveDir";

    # There is no cli option for these, so the ini is edited in place
    $ini = $this._path(@($env:APPDATA, "flameshot", "flameshot.ini"));
    # Backslash is an escape character in the ini
    $values = [ordered]@{
      savePath = $saveDir.Replace("\", "/")
      copyPathAfterSave = "true"
    }
    $lines = @(Get-Content -Path "$ini" |
      Where-Object { $_.Split("=")[0] -notin $values.Keys });
    $added = $values.Keys | ForEach-Object { "$_=$($values[$_])" };
    $lines = $lines | ForEach-Object {
      $_;
      if ($_ -eq "[General]") { $added; }
    };
    [IO.File]::WriteAllLines($ini, [string[]]$lines);

    $ret = & $cli config --check 2>&1 | Out-String;
    if (-not $ret.Contains("No errors detected")) {
      throw "Flameshot rejected its configuration: $ret";
    }
    Write-Host "Flameshot configured";
  }


  _configureBatteryInfoView() {
    if ($this._isTest) { return; }
    $name = "BatteryInfoView.cfg";
    $srcPath = $this._path(@($this._cfgDir, $name));
    $dstDir = $this._path(@("~", "apps", "NirSoft.BatteryInfoView"));
    New-Hardlink -Path "$dstDir" -Name $name -Value "$srcPath";
  }


  _configurePingoMeter() {
    if ($this._isTest) { return; }
    $srcPath = $this._path(@($this._cfgDir, "pingometer-cfg.txt"));
    $dstDir = $this._path(@(
      $env:LOCALAPPDATA,
      "Microsoft",
      "WinGet",
      "Packages",
      "EFLFE.PingoMeter__DefaultSource",
      "PingoMeter"
    ));
    $dstFileName = "config.txt";
    $dstPath = $this._path(@($dstDir, $dstFileName));
    if (Test-Path -Path "$dstPath") {
      Remove-Item "$dstPath" -Recurse -Force;
    }
    Write-Host "Creating hardlink $srcPath => $dstPath";
    New-Hardlink -Path "$dstDir" -Name "$dstFileName" -Value "$srcPath";
  }


  # Wox stores settings in SQLite; the schema is created by Wox itself on
  # first start, so start it once, wait for its control port, quit it cleanly
  # and import wox-settings.sql. Wox is started again at the end so it applies
  # EnableAutostart@windows to HKCU Run itself.
  _configureWox() {
    if ($this._isTest) { return; }
    # Winget adds Links to the machine PATH, but not to this session
    $links = $this._path(@($env:ProgramFiles, "WinGet", "Links"));
    $woxExe = $this._path(@($links, "wox-windows-amd64.exe"));
    $sqliteExe = $this._path(@($links, "sqlite3.exe"));
    foreach ($exe in @($woxExe, $sqliteExe)) {
      if (-not (Test-Path -Path "$exe")) { throw "$exe not found" }
    }
    $woxDir = $this._path(@("~", ".wox"));

    # Entire user data dir is symlinked; git tracks only plugins. Wox writes
    # in-memory state back on exit, so it must not run during the swap.
    $this._stopWox();
    $srcDir = $this._path(@($this._cfgDir, "wox"));
    $linkDir = $this._path(@($woxDir, "wox-user"));
    New-Dir -Path "$woxDir";
    $item = Get-Item -Path "$linkDir" -Force -ErrorAction SilentlyContinue;
    if ($item -and -not $item.LinkType) {
      # Keep notes, clipboard history and other local data.
      Copy-Item -Path "$linkDir\*" -Destination "$srcDir" -Recurse -Force;
      Remove-Item "$linkDir" -Recurse -Force;
    }
    elseif ($item) {
      # Windows PowerShell's 'Remove-Item -Recurse' on a dir symlink deletes
      # the target's content.
      $item.Delete();
    }
    Write-Host "Creating dir softlink $srcDir => $linkDir";
    New-Softlink -Path "$woxDir" -Name "wox-user" -Value "$srcDir";

    $locFile = $this._path(@($woxDir, ".userdata.location"));
    $userDataDir = $this._path(@($woxDir, "wox-user"));
    if (Test-Path -Path "$locFile") {
      $userDataDir = (Get-Content -Path "$locFile" -Raw).Trim();
    }
    $db = $this._path(@($userDataDir, "wox.db"));

    if (-not (Test-Path -Path "$db")) {
      Write-Host "Starting Wox to create $db";
      Start-Process -FilePath "$woxExe";
      $lockFile = $this._path(@($woxDir, "wox.lock"));
      $ready = $false;
      for ($i = 0; $i -lt 100; $i++) {
        # A stale lock file from a previous run points to a dead port
        $port = Get-Content -Path "$lockFile" -Raw -ErrorAction SilentlyContinue;
        if ($port) {
          try {
            $uri = "http://127.0.0.1:$($port.Trim())/ping";
            $ret = Invoke-RestMethod -Uri $uri -TimeoutSec 1;
            if ($ret.Success) { $ready = $true; break; }
          }
          catch {}
        }
        Start-Sleep -Milliseconds 200;
      }
      if (-not $ready) { $this._stopWox(); throw "Wox did not start in 20 seconds" }
    }
    # Also covers re-runs with Wox running, so its cached settings are not
    # written back over the imported ones
    $this._stopWox();

    Write-Host "Importing Wox settings into $db";
    $sqlPath = $this._path(@($this._cfgDir, "wox-settings.sql"));
    Get-Content -Path "$sqlPath" -Raw | & "$sqliteExe" "$db";
    if ($LASTEXITCODE -ne 0) { throw "Failed to import Wox settings" }
    Start-Process -FilePath "$woxExe";
  }


  # Match by command line, the exe name depends on how Wox was installed
  [array] _getWoxProcesses($flag) {
    return @(Get-CimInstance Win32_Process | Where-Object {
      $_.CommandLine -like "*$flag*" });
  }


  # Newer Wox runs under a crash supervisor that relaunches a child killed
  # forcibly but treats exit code 0 as a clean exit
  _stopWox() {
    if ($this._isTest) { return; }
    # The supervisor has no window, only a forced kill works; it does not
    # kill the child, and without it a killed child is not relaunched
    foreach ($p in $this._getWoxProcesses("--bug-aware-supervisor")) {
      Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue;
    }
    foreach ($p in $this._getWoxProcesses("--bug-aware-child")) {
      # WM_CLOSE: Wox exits with code 0 once its last window is destroyed
      & taskkill /PID $p.ProcessId;
      if ($LASTEXITCODE -eq 0) {
        Wait-Process -Id $p.ProcessId -Timeout 20 -ErrorAction SilentlyContinue;
      }
      Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue;
    }
  }


  _registerBatteryInfoViewStartup() {
    if ($this._isTest) { return; }
    $startDir = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup"
    if (Test-Path -Path "$startDir\battery-info-view.bat") {
      Remove-Item "$startDir\battery-info-view.bat" -Recurse -Force;
    }
    $content = "pwsh -Command Start-Process BatteryInfoView.exe";
    $content += " -WindowStyle Hidden";
    $name = "battery-info-view.bat"
    New-File -Path $startDir -Name $name -Value "$content";
  }


  _registerPingometerStartup() {
    if ($this._isTest) { return; }
    $startDir = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup"
    if (Test-Path -Path "$startDir\pingometer.bat") {
      Remove-Item "$startDir\pingometer.bat" -Recurse -Force;
    }
    $content = "set PKG_DIR=%LOCALAPPDATA%\Microsoft\WinGet\Packages"
    $content += "`nset SRC_DIR=%PKG_DIR%\EFLFE.PingoMeter__DefaultSource"
    $content += "`nset APP_DIR=%SRC_DIR%\PingoMeter"
    $content += "`npwsh -Command Start-Process PingoMeter.exe";
    $content += " -WindowStyle Hidden";
    $content += " -WorkingDirectory %APP_DIR%";
    $name = "pingometer.bat";
    New-File -path $startDir -Name $name -Value "$content";
  }


  _addToPath($subpath) {
    $root = "HKLM:\SYSTEM\CurrentControlSet\Control";
    $uri = "$root\Session Manager\Environment";
    $name = "Path";
    $ret = Get-ItemProperty -Path $uri -Name $name `
      -ErrorAction SilentlyContinue;
    if ($ret) {
      $path = $ret.Path;
      if (-not $path.Contains($subpath)) {
        $path = "${path};$subpath";
        # Requires reboot
        Set-ItemProperty $uri -Name $name -Value $path;
      }
    }
  }


  _setEnv($name, $val) {
    $root = "HKLM:\SYSTEM\CurrentControlSet\Control";
    $uri = "$root\Session Manager\Environment";
    $ret = Get-ItemProperty -Path $uri -Name $name `
      -ErrorAction SilentlyContinue;
    if ($ret) {
      # Requires reboot
      Set-ItemProperty $uri -Name $name -Value $val;
    }
    else {
      New-ItemProperty `
        -Path $uri `
        -PropertyType String `
        -Name $name `
        -Value $val `
        -Force;
    }
  }

  # Apps that are not used anymore but have non-trivial install instructions
  _notUsed() {
    $this._InstallBinApp("Chocolatey.Chocolatey", $this._path(
      @($env:ProgramData, "chocolatey", "bin")));
    # Windows 11 now has sudo under "developer settings". It's worse than
    # this one, since it spawns new terminal windows instead of resuing
    # the current one.
    $this._installApp("gerardog.gsudo");
  }
}

# Stop on unhandled exceptions.
$ErrorActionPreference = "Stop";
$pathIntrinsics = $ExecutionContext.SessionState.Path;
$app = [App]::new($args, $pathIntrinsics);
$app.configure();

# TODO: try to use rainmeter with "always on top" over-taskbar skin.
# TODO: configure no reboot reg key if it works, https://vk.cc/cEEWuN
