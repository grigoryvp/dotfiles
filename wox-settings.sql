-- Wox settings kept under version control.
-- Regenerate with `wox-cfg-export`, apply with `wox-cfg-import` (shell-cfg.sh).
-- Booleans are stored by Wox as plain 'true'/'false' strings.

-- Skip the first-run onboarding window on a fresh user data directory.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('OnboardingFinished','true');

-- Start with the OS. Wox reconciles the platform autostart mechanism with this
-- key on every start: HKCU Run on Windows, the launch agent
-- '~/Library/LaunchAgents/com.github.wox.plist' on macOS. The key is
-- platform-suffixed and each platform reads only its own suffix.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableAutostart@windows','true');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableAutostart@darwin','true');

-- Tray icon: Wox is opened by a hotkey, so the icon only takes up menu bar
-- space. Hiding it leaves the app running.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('ShowTray','false');

-- Launcher window: the defaults re-show the last query and recent items on
-- open and keep the window up after focus moves away, which exposes them
-- during screen sharing.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('LaunchMode','fresh');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('StartPage','blank');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('HideOnLostFocus','true');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('HideOnStart','true');

-- Anonymous usage telemetry: daily presence ping to wox-telemetry.qlf.workers.dev.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableAnonymousUsageStats','false');

-- Self-update: downloads the DMG in the background every 6 hours and checks
-- it only against an MD5 from the same unsigned manifest, with no codesign
-- check. Homebrew updates the cask instead.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableAutoUpdate','false');

-- Daily backup of the user data dir: it skips symlinks, so with '~/.wox/wox-user'
-- linked to dotfiles it copies nothing and retries hourly. When it did work,
-- it kept extra copies of clipboard and query history in '~/.wox/backup'.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableAutoBackup','false');

-- Selection hotkey: when the Accessibility API returns nothing, Wox simulates
-- Cmd+C and leaves the selection in the clipboard. An empty value registers
-- no hotkey; the Selection plugin only adds actions and stays enabled.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('SelectionHotkey@windows','');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('SelectionHotkey@darwin','');
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('SelectionHotkey@linux','');

-- Seasonal launcher animations (falling snow, icicles), on by default since 2.5.2.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('HolidayDecorations','false');

-- Wox Light theme. The default Wox Glass is dark regardless of system appearance.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('ThemeId','92dc0ea7-a52f-4b0a-9f0d-7cb36a634860');

-- Live info (a clock by default) beside the query box.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('EnableGlance','false');

-- Wox Doctor checks hidden from the launcher toolbar, as a JSON array of check
-- types. Disabling the Doctor plugin does not help: the core runs the checks.
INSERT OR REPLACE INTO wox_settings(key,value) VALUES('IgnoredDoctorChecks','["accessibility"]');

-- File Search: its FSEvents indexer re-scans the whole home directory in a loop
-- when a busy tree (e.g. a local ClickHouse data volume) overflows the event
-- queue, pinning a CPU core.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('979d6363-025a-4f51-88d3-0b04e9dc56bf','Disabled','true');

-- Clipboard History: keeps copied text (including credentials) in plain text
-- inside wox.db and clipboard.db.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('5f815d98-27f5-488d-a756-c317ea39935b','Disabled','true');

-- Converter: polls exchange rates (HKAB) and crypto prices (CoinGecko) on a
-- schedule in the background.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('a48dc5f0-dab9-4112-b883-b68129d6782b','Disabled','true');

-- Browser Bookmarks: sends every bookmarked domain to Google's favicon service
-- at startup.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('95d041d3-be7e-4b20-8517-88dda2db280b','Disabled','true');

-- URL: sends domains from the recent URL history to Google's favicon service
-- at startup.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('1af58721-6c97-4901-b291-620daf08d9c9','Disabled','true');

-- Browser: listens on 127.0.0.1:34988 for the browser extension and fetches
-- favicons from Google on every tab update.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('8f68a760-86a0-46a9-b331-58dcaf091daa','Disabled','true');

-- Screenshot: decodes and resizes its whole capture history at startup.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('78fc701b-a87e-4d5f-a7f2-13cbad9f7d1d','Disabled','true');

-- Media Player: keeps a 1 Hz ticker alive that cannot be stopped without a restart.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('b8f3d4e5-6c7a-4b9c-8d1e-2f3a4b5c6d7e','Disabled','true');

-- Quick Jump: installs a global keyboard tap while Finder or a file dialog is active.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('6cde8bec-3f19-44f6-8a8b-d3ba3712d04e','Disabled','true');

-- Shell: runs '> command' via the shell on Enter. Wox 2.5.2 and earlier accept
-- unauthenticated deeplinks on the loopback control port, so a web page can
-- prefill a command and leave one Enter to run it.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('8a4b5c6d-7e8f-9a0b-1c2d-3e4f5a6b7c8d','Disabled','true');

-- AI Chat: once an AI provider is configured, the model gets bash, write and
-- edit tools that run without per-call approval.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('a9cfd85a-6e53-415c-9d44-68777aa6323d','Disabled','true');

-- AI Command: sends the selected text to the configured AI provider.
INSERT OR REPLACE INTO plugin_settings(plugin_id,key,value) VALUES('c9910664-1c28-47ae-bad6-e7332a02d471','Disabled','true');
