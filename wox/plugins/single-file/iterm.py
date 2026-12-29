# {
#   "Id": "266404ee-82fa-45e4-adb8-732ff9ecd7c2",
#   "Name": "iTerm",
#   "Author": "Grigory Petrov",
#   "Version": "0.1.0",
#   "MinWoxVersion": "2.4.2",
#   "Runtime": "Python",
#   "Description": "Manage the iTerm AutoLaunch scripts",
#   "Icon": "emoji:🖥️",
#   "TriggerKeywords": ["iterm"],
#   "SupportedOS": ["Macos"],
#   "Commands": [
#     {"Command": "reload", "Description": "Restart the iTerm scripts that changed"}
#   ]
# }

# Wox front end of the iTerm scripts; the logic lives in
# iterm/Scripts/AutoLaunch/reload.py.

import sys
from pathlib import Path

from wox_plugin import (
    ActionContext,
    Context,
    PluginInitParams,
    Query,
    QueryResponse,
    Result,
    ResultAction,
    WoxImage,
)

# Wox runs the plugin without its directory on sys.path.
sys.path.append(str(Path(__file__).parent))
from shared.commands import match_commands
from shared.iterm_rpc import invoke_iterm

ICON = WoxImage.new_emoji("🖥️")
COMMANDS = {
    "reload": "Restart the iTerm scripts that changed",
}


class ITerm:
    async def init(self, ctx: Context, params: PluginInitParams) -> None:
        self.api = params.api

    async def query(self, ctx: Context, query: Query) -> QueryResponse:
        # Wox sets the command only after a space, until then it's in the search.
        names = match_commands(COMMANDS, query.command or query.search)
        return QueryResponse(results=[self.rpc_result(name) for name in names])

    # Calls iterm_<name>() in iterm/Scripts/AutoLaunch/reload.py.
    def rpc_result(self, name: str) -> Result:
        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(f"iterm_{name}()")
            if error:
                await self.api.notify(ctx, f"iterm {name}: {error}")

        return Result(
            title=f"iterm {name}",
            sub_title=COMMANDS[name],
            icon=ICON,
            actions=[ResultAction(name="Run", action=run)],
        )


plugin = ITerm()
