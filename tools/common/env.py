import os
import shlex
import sys
from pathlib import Path


def from_file(name: str) -> str:
    """Value from ~/.env, empty if missing. The last line wins, as in a shell."""
    path = Path.home() / ".env"
    found = ""
    for line in path.read_text().splitlines() if path.exists() else []:
        key, _, value = line.strip().removeprefix("export ").partition("=")
        if key.strip() == name:
            found = "".join(shlex.split(value, comments=True))
    return found


def secret(name: str) -> str:
    # An empty token would let everyone in
    if value := os.environ.get(name) or from_file(name):
        return value
    sys.exit(f"❌ {name} is not set in ~/.env")
