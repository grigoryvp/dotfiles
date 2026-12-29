import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).parent.parent
sys.path.insert(0, str(HOOKS))


# glab hosts come from the user's config, so tests get their own.
@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    config = tmp_path / ".config" / "glab-cli" / "config.yml"
    config.parent.mkdir(parents=True)
    config.write_text(
        "host: gitlab.com\n"
        "hosts:\n"
        "    gitlab.com:\n"
        "        api_host: gitlab.com\n"
        "    gitlab.example.org:\n"
        "        api_host: gitlab.example.org\n"
        "last_seen_version: v1.0.0\n"
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path
