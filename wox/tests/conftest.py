# Tests live outside the plugins dir: Wox loads every file there.
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PLUGINS_DIR = Path(__file__).parent.parent / "plugins" / "single-file"
sys.path.insert(0, str(PLUGINS_DIR))


# What a plugin's query() reads of wox_plugin.Query.
def make_query(keyword: str, command: str = "", search: str = "") -> SimpleNamespace:
    raw = " ".join(part for part in (keyword, command, search) if part)
    return SimpleNamespace(
        trigger_keyword=keyword, command=command, search=search, raw_query=raw
    )


# Runs a plugin query and the first action of each result, returning the
# iTerm expressions the actions invoke instead of running osascript.
@pytest.fixture
def run_query(monkeypatch):
    def run(module, keyword: str, command: str = "", search: str = ""):
        invoked: list[str] = []

        async def invoke_iterm(expression: str) -> None:
            invoked.append(expression)

        monkeypatch.setattr(module, "invoke_iterm", invoke_iterm)

        async def main():
            response = await module.plugin.query(
                None, make_query(keyword, command, search)
            )
            for result in response.results:
                if result.actions and result.actions[0].name != "Select":
                    await result.actions[0].action(None, None)
            return response.results

        return asyncio.run(main()), invoked

    return run
