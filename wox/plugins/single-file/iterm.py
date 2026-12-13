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

import asyncio

from wox_plugin import (
    ActionContext,
    ChangeQueryParam,
    Context,
    PluginInitParams,
    Query,
    QueryResponse,
    QueryType,
    Result,
    ResultAction,
    WoxImage,
)

ICON = WoxImage.new_emoji("🖥️")
COMMANDS = {
    "reload": "Restart the iTerm scripts that changed",
}


# Returns the error text, or None on success. RPCs return before doing their
# work, so its outcome shows up in Observability next to the notch.
# The expression goes in argv, so it needs no AppleScript escaping.
async def invoke_iterm(expression: str) -> str | None:
    proc = await asyncio.create_subprocess_exec(
        "osascript",
        "-e",
        "on run argv",
        "-e",
        'tell application id "com.googlecode.iterm2" to '
        "invoke API expression (item 1 of argv)",
        "-e",
        "end run",
        expression,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    return stderr.decode().strip() if proc.returncode else None


class ITerm:
    async def init(self, ctx: Context, params: PluginInitParams) -> None:
        self.api = params.api

    async def query(self, ctx: Context, query: Query) -> QueryResponse:
        if query.command in COMMANDS:
            results = [self.rpc_result(query.command)]
        else:
            results = [self.command_result(query, name) for name in COMMANDS]
        return QueryResponse(results=results)

    def command_result(self, query: Query, name: str) -> Result:
        async def complete(ctx: Context, _: ActionContext) -> None:
            await self.api.change_query(
                ctx,
                ChangeQueryParam(
                    query_type=QueryType.INPUT,
                    query_text=f"{query.trigger_keyword} {name} ",
                ),
            )

        return Result(
            title=f"iterm {name}",
            sub_title=COMMANDS[name],
            icon=ICON,
            actions=[
                ResultAction(
                    name="Select",
                    action=complete,
                    prevent_hide_after_action=True,
                )
            ],
        )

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
