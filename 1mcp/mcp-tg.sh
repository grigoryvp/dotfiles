#!/bin/sh
# The Telegram app credentials are kept in ~/.env, which launchd does not load
. "$HOME/.env"
exec answer_pings.py mcp-tg
