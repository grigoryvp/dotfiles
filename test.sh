#!/bin/sh
# Runs the tests and linters of Hammerspoon, iTerm and Wox plugins, the
# MCP servers and gateway, the OBS template, agent hooks and tools. See
# AGENTS.md.
# Exits non-zero on the first failure.
set -e
cd "$(dirname "$0")"

# iTerm runs its scripts on Python 3.12.
py() {
  uv run --quiet --no-project --python 3.12 "$@"
}

echo "hammerspoon: lua tests"
if ! command -v lua >/dev/null; then
  echo "lua not found" >&2
  exit 1
fi
# The code under test prints its own diagnostics, failures go to stderr.
(cd hammerspoon && lua test.lua >/dev/null)

echo "iterm: pytest"
# The iterm2 package imports websockets.legacy, which warns on import.
py --with pytest --with pytest-timeout --with iterm2 pytest --quiet \
  -p no:cacheprovider --timeout 120 \
  -W "ignore:websockets.legacy is deprecated:DeprecationWarning" iterm/tests

# Separate runs: both have a gm module.
echo "wox: pytest"
py --with pytest --with pytest-timeout --with wox-plugin pytest --quiet -p no:cacheprovider --timeout 120 wox/tests

for dir in 1mcp agents/mcp; do
  echo "$dir: pytest"
  py --with numpy --with soundfile==0.13.1 --with pytest --with pytest-timeout pytest --quiet -p no:cacheprovider \
    --timeout 120 "$dir/tests"
done

# configure_macos.sh runs the script with the Python of macOS
echo "obs: pytest"
uv run --quiet --no-project --python 3.9 --with pytest --with pytest-timeout \
  pytest --quiet -p no:cacheprovider --timeout 120 obs/tests

echo "agent hooks: pytest"
hooks() {
  py --with tree-sitter --with tree-sitter-bash "$@"
}
hooks --with pytest --with pytest-timeout pytest --quiet -p no:cacheprovider \
  --timeout 120 agents/hooks/tests

echo "python: ruff"
# iTerm runs the scripts, so their shebangs need no executable bit.
ruff check --quiet --extend-ignore EXE001 iterm wox 1mcp agents/mcp obs .claude/hooks agents/hooks
ruff format --quiet --check iterm wox 1mcp agents/mcp obs .claude/hooks agents/hooks

echo "python: mypy"
# Run from the dirs, so the scripts' imports of each other resolve.
(cd iterm/Scripts/AutoLaunch && \
  py --with iterm2 --with mypy mypy --ignore-missing-imports *.py)
(cd wox/plugins/single-file && \
  py --with wox-plugin --with mypy mypy --ignore-missing-imports *.py)
for dir in 1mcp agents/mcp; do
  (cd "$dir" && py --with numpy --with mypy --with pytest mypy *.py tests)
done
(cd obs && py --with pytest --with mypy mypy template.py tests)
(cd agents/hooks && hooks --with pytest --with mypy mypy bash.py tests)

echo "tools: pytest, ruff, ty"
(
  cd tools
  uv run --quiet --locked pytest --quiet -rs -p no:cacheprovider
  uv run --quiet --locked ruff check --quiet .
  uv run --quiet --locked ruff format --quiet --check .
  uv run --quiet --locked ty check --quiet
)

echo "all passed"
