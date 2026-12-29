import json
from pathlib import Path

import iterm2
from iterm2 import PreferenceKey as Key

GLOBAL_PREFS: dict[Key | str, object] = {
    Key.PROMPT_ON_QUIT: False,
    Key.ONLY_WHEN_MORE_TABS: False,
    # General/Selection "Clicking on a command selects it"; absent from the enum.
    "ClickToSelectCommand": False,
    Key.THEME: 5,  # Minimal
    Key.HIDE_SCROLLBAR: True,
    Key.TAP_BAR_POSTIION: 2,  # Left
    Key.HIDE_TAB_BAR_WHEN_ONLY_ONE_TAB: False,
    Key.HIDE_TAB_NUMBER: False,
    Key.HTML_TAB_TITLES: True,
    # Absent from the enum. On a 16" MacBook Pro with the 15pt font this
    # leaves claude in a vertical split an 82-column text area (+2 columns
    # it reserves on the left) and m1+g right split is 80-column for diffs
    # and other commands.
    "LeftTabBarWidth": 248,
    # The enum's HIDE_TAB_CLOSE_BUTTON maps to a key iTerm2 3.7 no longer reads.
    "TabsHaveCloseButton": False,
    Key.HIDE_TAB_ACTIVITY_INDICATOR: True,
    Key.SHOW_TAB_NEW_OUTPUT_INDICATOR: False,
    Key.DIM_BACKGROUND_WINDOWS: True,
    Key.DIM_ONLY_TEXT: True,
    Key.SPLIT_PANE_DIMMING_AMOUNT: 0.6,
    # Advanced setting, absent from the enum. macOS can leave secure input
    # stuck on loginwindow until logout, keeping the icon in every session.
    "ShowSecureKeyboardEntryIndicator": False,
    # Advanced setting, absent from the enum; the key is the capitalized
    # setting name. See BACKGROUND.
    "MinimalTabStyleBackgroundColorDifference": 21 / 255,
}

COLOR_PRESET = "Solarized Dark"
# The Minimal theme paints the tab bar with the background shifted by
# "minimalTabStyleBackgroundColorDifference", up for a background darker than
# the shift: #001020 + 21 gives #152535, the menu bar tint color.
BACKGROUND = iterm2.Color(0, 16, 32)
# Also the tab title color in the Minimal theme. Light orange, the complement
# of the blue background.
FOREGROUND = iterm2.Color(0xE6, 0xAC, 0x73)
# Default color text in bold, like markdown bold in Claude Code. FOREGROUND
# with HSL lightness raised to 85%, as Solarized makes bold lighter.
BOLD = iterm2.Color(0xF3, 0xD9, 0xBE)
# "link" and "comment" of the color-theme repo's VSCode theme, for the rich
# tab branch (a git ref) and job lines.
LINK = iterm2.Color(0x66, 0xB2, 0xFF)
COMMENT = iterm2.Color(0x6B, 0x82, 0x99)
# The settings editor treats "custom." slots as user-added lines.
SEPARATOR_SLOT = "custom.separator"
# PostScript name of "JetBrainsMono Nerd Font Mono", as iTerm2 stores it.
FONT = "JetBrainsMonoNFM-Regular 15"
# Per window, tab and split, see "AWDS" in PROFILE_KEYS.
INITIAL_DIRECTORY = iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_ADVANCED
CUSTOM = iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM
RECYCLE = iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_RECYCLE
PROFILE_FLAGS = {
    # On by default in new profiles; then iTerm2 reads the "(Dark)" and
    # "(Light)" color keys and ignores the ones apply_colors() writes.
    "use_separate_colors_for_light_and_dark_mode": False,
    # High CPU load
    "blinking_cursor": False,
    "cursor_shadow": True,
    "silence_bell": True,
    # "Filter Alerts": notify on bell only.
    "send_bell_alert": True,
    "send_idle_alert": False,
    "send_new_output_alert": False,
    "send_session_ended_alert": False,
    "send_terminal_generated_alerts": False,
}
# Raw profile keys the iterm2 module has no working accessors for.
PROFILE_KEYS = {
    # A new window, also the one iTerm starts with; startup.py names its tab.
    "AWDS Window Option": CUSTOM.value,
    "AWDS Window Directory": str(Path.home() / "Documents"),
    "AWDS Tab Option": RECYCLE.value,
    "AWDS Pane Option": RECYCLE.value,
    # async_set_cursor_type() passes the enum to json.dumps() and raises.
    "Cursor Type": iterm2.CursorType.CURSOR_TYPE_VERTICAL.value,
    "Cursor Smooth Blink": True,
    # Fades always reach zero alpha; skip the hidden dwell and ease so the
    # cursor stays near-invisible only briefly.
    "Cursor Blink Hidden Dwell": 0,
    "Cursor Blink Visible Dwell": 0.2,
    "Cursor Blink Fade In Duration": 0.2,
    "Cursor Blink Fade Out Duration": 0.2,
    "Cursor Blink Fade In Curve": 2,  # Ease out
    "Cursor Blink Fade Out Curve": 1,  # Ease in
    "Show Rich Tab Content": True,
    # The default layout minus "builtin.directory", plus a separator line on
    # top: the Minimal theme draws no lines between vertical tabs.
    "Tab Content Layout": [
        {"id": SEPARATOR_SLOT, "size": "small"},
        {"id": "builtin.title", "size": "regular"},
        {"id": "builtin.subtitle", "size": "small"},
        {"id": "builtin.job", "size": "small"},
    ],
    # Rich tabs take the subtitle format from the window's profile, ignoring
    # per-session customizations, and evaluate it in each tab's current
    # session. gm.py sets the variable on the tabs it opens.
    "Subtitle": "\\(tab.user.branch)",
    # Without a color, Minimal draws lines in the text color at 50% alpha in
    # unselected tabs and secondary lines at 70% of that, which is barely
    # legible. Explicit colors aren't dimmed; the background marks the
    # selected tab. The job line keeps its status in the program's color.
    "Tab Content Lines": {
        # Box-drawing glyphs fill their advance, so they join into a solid
        # line. Longer than the tab bar would end in an ellipsis.
        SEPARATOR_SLOT: {"text": "─" * 21, "bold": True},
        "builtin.title": {"color": FOREGROUND.get_dict()},
        "builtin.subtitle": {"color": LINK.get_dict()},
        "builtin.job": {"color": COMMENT.get_dict()},
    },
}

# RPCs served by split.py. iTerm's own cmd-d and shift-cmd-d split 50/50.
HORIZONTAL_SPLIT_FUNCTION = "custom_horizontal_split"
VERTICAL_SPLIT_FUNCTION = "custom_vertical_split"
# RPC served by new_tab.py. iTerm's own cmd-t doesn't ask for a title.
NEW_TAB_FUNCTION = "custom_new_tab"


async def get_pref(connection, key: Key | str):
    # iterm2.async_get_preference() rejects plain strings; go through the RPC.
    name = key.value if isinstance(key, Key) else key
    proto = await iterm2.rpc.async_get_preference(connection, name)
    result = proto.preferences_response.results[0].get_preference_result
    return json.loads(result.json_value)


async def apply_global_prefs(connection):
    for key, wanted in GLOBAL_PREFS.items():
        if await get_pref(connection, key) != wanted:
            await iterm2.async_set_preference(connection, key, wanted)


def same_color(a, b):
    if a is None or b is None:
        return False
    return all(
        round(getattr(a, c)) == round(getattr(b, c))
        for c in ("red", "green", "blue", "alpha")
    )


async def apply_colors(connection, profile):
    preset = await iterm2.ColorPreset.async_get(connection, COLOR_PRESET)
    if preset is None:
        return
    wanted = {c.key: c for c in preset.values}
    wanted["Background Color"] = BACKGROUND
    wanted["Foreground Color"] = FOREGROUND
    wanted["Bold Color"] = BOLD
    if all(same_color(profile.get_color_with_key(k), c) for k, c in wanted.items()):
        return
    await profile.async_set_color_preset(preset)
    await profile.async_set_background_color(BACKGROUND)
    await profile.async_set_foreground_color(FOREGROUND)
    await profile.async_set_bold_color(BOLD)


async def apply_profile(connection):
    profile = await iterm2.Profile.async_get_default(connection)
    await apply_colors(connection, profile)

    if profile.initial_directory_mode != INITIAL_DIRECTORY.value:
        await profile.async_set_initial_directory_mode(INITIAL_DIRECTORY)
    if profile.normal_font != FONT:
        await profile.async_set_normal_font(FONT)
    # Getters return 0/1, or None for keys never written; some of those
    # default to on, so None must be written too.
    for name, wanted in PROFILE_FLAGS.items():
        if getattr(profile, name) != wanted:
            await getattr(profile, f"async_set_{name}")(wanted)
    for key, wanted in PROFILE_KEYS.items():
        if profile._simple_get(key) != wanted:
            await profile._async_simple_set(key, wanted)


def make_key_bindings():
    def binding(character, keycode, modifiers, function):
        return iterm2.KeyBinding(
            character=ord(character),
            modifiers=modifiers,
            # Keycode lets iTerm match the physical key in non-Latin layouts
            # when "language-agnostic key bindings" is enabled.
            keycode=keycode,
            action=iterm2.BindingAction.INVOKE_SCRIPT_FUNCTION,
            param=f"{function}()",
            version=None,
            label=None,
        )

    return [
        binding(
            "t", iterm2.Keycode.ANSI_T, [iterm2.Modifier.COMMAND], NEW_TAB_FUNCTION
        ),
        binding(
            "d",
            iterm2.Keycode.ANSI_D,
            [iterm2.Modifier.COMMAND],
            VERTICAL_SPLIT_FUNCTION,
        ),
        # Shift makes charactersIgnoringModifiers uppercase, so iTerm looks up "D".
        binding(
            "D",
            iterm2.Keycode.ANSI_D,
            [iterm2.Modifier.SHIFT, iterm2.Modifier.COMMAND],
            HORIZONTAL_SPLIT_FUNCTION,
        ),
    ]


async def apply_key_bindings(connection):
    """Bind cmd-t, cmd-d and shift-cmd-d in Preferences > Keys so new machines need no manual setup."""
    wanted = make_key_bindings()
    # The helper fails to decode the "null" an unset map returns on a fresh install.
    try:
        bindings = await iterm2.async_get_global_key_bindings(connection)
    except TypeError:
        bindings = []
    if all(b in bindings for b in wanted):
        return
    keys = {b.key for b in wanted}
    bindings = [b for b in bindings if b.key not in keys] + wanted
    await iterm2.async_set_global_key_bindings(connection, bindings)


async def main(connection):
    await apply_global_prefs(connection)
    await apply_profile(connection)
    await apply_key_bindings(connection)


iterm2.run_until_complete(main)
