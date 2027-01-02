#!/bin/sh
# Runs the periodic tasks once, started every hour on macOS and Linux. See
# specs/periodic.md. Windows has periodic.ps1.

cd ~ || exit 1
# Same as on Windows, where screen-mcp locks the files of the default one
export UV_PROJECT_ENVIRONMENT=.venv-periodic
export PYTHONUNBUFFERED=1
exec uv run --project ~/dotfiles/tools --frozen --no-dev python -m periodic
