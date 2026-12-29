# {
#   "Id": "fc261a7b-5456-4e4e-a761-4f1050941652",
#   "Name": "Skill Manager",
#   "Author": "Grigory Petrov",
#   "Version": "0.1.0",
#   "MinWoxVersion": "2.4.2",
#   "Runtime": "Python",
#   "Description": "Agent skills from git repos in ~/skills",
#   "Icon": "emoji:🧩",
#   "TriggerKeywords": ["sm"],
#   "SupportedOS": ["Macos"],
#   "Commands": [
#     {"Command": "sync", "Description": "Link skills from ~/skills into the agents"},
#     {"Command": "pull", "Description": "Pull the skill repos and link their skills"}
#   ]
# }

# Wox front end of Skill Manager; the logic lives in iterm/Scripts/AutoLaunch/sm.py.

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

ICON = WoxImage.new_emoji("🧩")
COMMANDS = {
    "sync": "Link skills from ~/skills into the agents",
    "pull": "Pull the skill repos and link their skills",
}


class SkillManager:
    async def init(self, ctx: Context, params: PluginInitParams) -> None:
        self.api = params.api

    async def query(self, ctx: Context, query: Query) -> QueryResponse:
        # Wox sets the command only after a space, until then it's in the search.
        names = match_commands(COMMANDS, query.command or query.search)
        return QueryResponse(results=[self.rpc_result(name) for name in names])

    # Calls sm_<name>() in iterm/Scripts/AutoLaunch/sm.py.
    def rpc_result(self, name: str) -> Result:
        async def run(ctx: Context, _: ActionContext) -> None:
            error = await invoke_iterm(f"sm_{name}()")
            if error:
                await self.api.notify(ctx, f"sm {name}: {error}")

        return Result(
            title=f"sm {name}",
            sub_title=COMMANDS[name],
            icon=ICON,
            actions=[ResultAction(name="Run", action=run)],
        )


plugin = SkillManager()
