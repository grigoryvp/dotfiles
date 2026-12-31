# Local MCP servers

The servers in `agents/mcp/` share the legacy stdio protocol in
`stdio_tool.py`. The [gateway](1mcp.spec.md) may start a fresh process
for each Claude Code call. Discovery must work without opening devices.

## Image preview

Claude Code displays images returned by `preview_image_in_terminal` in
the chat. Images opened with Read reach only the model. The server uses
only the standard library to keep startup cheap.

Paths must be absolute because the gateway and the agent session can have
different working directories. Files over 2 MB are refused so the caller
can choose how to resize them. Base64 adds a third to the size and 1mcp
rejects results over 4 MiB.

## Mic

The first `get_recent_audio` call starts a detached worker and reports
that recording started. Subsequent calls return up to 60 seconds of mono
PCM16 WAV at 24 kHz. All clients with the `mic` grant share this buffer.

The worker keeps raw audio in memory and exits after 10 idle minutes.
The stdio bridge uses HTTP over a Unix socket in a private directory
owned by the user. No TCP port is exposed. `uv` supplies sounddevice.
macOS microphone access is needed on first use.

## Speaker

`play(path)` takes an absolute local path and waits for playback to finish
so the agent can listen for a reply afterwards. It normalizes the entire
clip to full peak in memory with one gain for all channels, preserving
the source file and system volume. Clips longer than 240 seconds are
rejected to fit the gateway's 300-second request timeout.
Playback has a separate `speaker` grant.
