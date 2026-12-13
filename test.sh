#!/bin/sh
# Runs the tests and linters of Hammerspoon, iTerm and Wox plugins; see
# AGENTS.md. Exits non-zero on the first failure.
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
py --with pytest --with iterm2 pytest --quiet -p no:cacheprovider iterm/tests

# Separate runs: both have a gm module.
echo "wox: pytest"
py --with pytest --with wox-plugin pytest --quiet -p no:cacheprovider wox/tests

echo "python: ruff"
# iTerm runs the scripts, so their shebangs need no executable bit.
ruff check --quiet --extend-ignore EXE001 iterm wox
ruff format --quiet --check iterm wox

echo "python: mypy"
# Run from the dirs, so the scripts' imports of each other resolve.
(cd iterm/Scripts/AutoLaunch && \
  py --with iterm2 --with mypy mypy --ignore-missing-imports *.py)
(cd wox/plugins/single-file && \
  py --with wox-plugin --with mypy mypy --ignore-missing-imports *.py)

echo "all passed"
