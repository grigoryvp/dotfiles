# {
#   "Id": "098eda1e-bd21-4fde-a7da-576491097080",
#   "Name": "Bookmarks",
#   "Author": "Grigory Petrov",
#   "Version": "0.1.0",
#   "MinWoxVersion": "2.5.2",
#   "Runtime": "Python",
#   "Description": "iTerm tabs of the directories in bookmarks.json",
#   "Icon": "emoji:🔖",
#   "TriggerKeywords": ["bookmarks"],
#   "SupportedOS": ["Macos"]
# }

# Wox front end of Bookmarks; the logic lives in
# iterm/Scripts/AutoLaunch/bookmarks.py.

import json
import sys
from pathlib import Path

from wox_plugin import (
    ActionContext,
    Context,
    GetTriggerKeywordsOption,
    PluginInitParams,
    Query,
    QueryResponse,
    RegisterTriggerKeywordOption,
    Result,
    ResultAction,
    UnregisterTriggerKeywordOption,
    WoxImage,
)

# Wox runs the plugin without its directory on sys.path.
sys.path.append(str(Path(__file__).parent))
from shared.iterm_rpc import invoke_iterm

ICON = WoxImage.new_emoji("🔖")
# Resolved, since the Wox data dir is a symlink into dotfiles.
CONFIG_PATH = Path(__file__).resolve().parents[3] / "bookmarks.json"


class Bookmarks:
    async def init(self, ctx: Context, params: PluginInitParams) -> None:
        self.api = params.api

    async def query(self, ctx: Context, query: Query) -> QueryResponse:
        bookmarks = json.loads(CONFIG_PATH.read_text())
        if query.trigger_keyword in bookmarks:
            commands = [query.trigger_keyword]
        else:
            # "bookmarks", or a command removed from the config.
            await self.sync_keywords(ctx, list(bookmarks))
            search = query.search.strip()
            commands = [c for c in bookmarks if c.startswith(search)]
        return QueryResponse(results=[self.result(c, bookmarks[c]) for c in commands])

    # Wox keeps the registered keywords across restarts.
    async def sync_keywords(self, ctx: Context, commands: list[str]) -> None:
        result = await self.api.get_trigger_keywords(ctx, GetTriggerKeywordsOption())
        current = result.trigger_keywords
        for keyword in current:
            # Has no effect on the keyword from the header.
            if keyword not in commands:
                await self.api.unregister_trigger_keyword(
                    ctx, UnregisterTriggerKeywordOption(keyword)
                )
        for command in commands:
            if command in current:
                continue
            registered = await self.api.register_trigger_keyword(
                ctx, RegisterTriggerKeywordOption(command)
            )
            if not registered.success:
                await self.api.notify(
                    ctx, f"bookmarks: {command} is taken by another plugin"
                )

    # Calls bookmarks_go() in iterm/Scripts/AutoLaunch/bookmarks.py.
    def result(self, command: str, bookmark: dict[str, str]) -> Result:
        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(f'bookmarks_go(command: "{command}")')
            if error:
                await self.api.notify(ctx, f"{command}: {error}")

        return Result(
            title=command,
            sub_title=f"{bookmark['tab']}: {bookmark['path']}",
            icon=ICON,
            actions=[ResultAction(name="Open", action=run)],
        )


plugin = Bookmarks()
