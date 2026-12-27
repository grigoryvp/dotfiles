# In a subdirectory, since Wox loads every .py next to the plugins as a plugin.
import asyncio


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
