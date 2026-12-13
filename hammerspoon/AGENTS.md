# Hammerspoon

Brief descriptions of the features: only what is not obvious from the code.

# TODO

- Tint the menu bar background #152535, like VSCode panels and the iTerm
  tab bar. Menu Bar Tint was dropped: with many fullscreen windows macOS
  forces its own menu bar color over the tint, which looks like an
  undocumented feature or a bug.

# URL shortener

Replaces the URL in the clipboard with a short one from the VK API
(`utils.getShortLink`). Called from the menu ("Shorten URL", and
"Shorten & trim URL" that drops the query string first) and by Karabiner
with the `shorten_url` HTTP command.

The VK token is `VK_SHORTENER_TOKEN` from `~/.env`, read on start:
Hammerspoon is not started from a shell and parses the file itself.
`configure_macos.sh` writes it once from the `vk.gvp-url-shortener` entry
of `auth/passwords.kdbx`, so no master password is asked at runtime.
