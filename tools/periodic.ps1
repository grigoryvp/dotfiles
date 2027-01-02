# Runs the periodic tasks once, started every hour on Windows. See
# specs/periodic.md. macOS and Linux have periodic.sh.

Set-Location ~;
# The running screen-mcp locks the files of the default one
$env:UV_PROJECT_ENVIRONMENT = ".venv-periodic";
$env:PYTHONUNBUFFERED = "1";
# Otherwise output to a file is not in UTF-8
$env:PYTHONUTF8 = "1";
# PowerShell would reencode the output
$cmd = "uv run --project dotfiles\tools --frozen --no-dev python -m periodic";
& cmd /c "$cmd >> AppData\Local\periodic.log 2>&1";
exit $LASTEXITCODE;
