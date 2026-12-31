import hmac
import time
from typing import Annotated, Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import capture
from .journal import Journal

# Claude downscales larger images itself
DEFAULT_SIDE = 1568


class BearerAuth:
    def __init__(self, app: ASGIApp, token: str, journal: Journal) -> None:
        self._app = app
        self._expected = f"Bearer {token}".encode()
        self._journal = journal

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(given, self._expected):
                # configure_win.ps1 checks for 401 without a token at each run
                if given:
                    self._journal.event("denied", path=scope["path"])
                await PlainTextResponse("Unauthorized", 401)(scope, receive, send)
                return
        await self._app(scope, receive, send)


def build(token: str, journal: Journal) -> ASGIApp:
    server = MCPServer("screen")

    @server.tool(structured_output=False)
    def get_screenshot(
        display: Annotated[
            int, Field(ge=0, description="Display number from 1, 0 for the primary")
        ] = 0,
        region: Annotated[
            tuple[int, int, int, int] | None,
            Field(
                description="x, y, width, height in pixels of the full-size screen, "
                "to read small text without downscaling"
            ),
        ] = None,
        max_side: Annotated[
            int, Field(ge=0, description="Downscale to this size, 0 for full size")
        ] = DEFAULT_SIDE,
        format: capture.Format = "jpeg",
        quality: Annotated[int, Field(ge=1, le=95, description="For jpeg")] = 80,
    ) -> list[Any]:
        """Take a screenshot of the computer this server runs on.

        The defaults suit a look at the whole screen. The reply has the full
        screen size to choose a region from.
        """
        params = {
            "display": display,
            "region": region,
            "max_side": max_side,
            "format": format,
            "quality": quality,
        }
        started = time.monotonic()
        try:
            shot = capture.render(
                capture.grab(display), region, max_side, format, quality
            )
        except Exception as e:
            journal.event("error", params=params, error=f"{type(e).__name__}: {e}")
            # The text of other exceptions does not reach the client
            raise ToolError(str(e)) from e
        journal.event(
            "screenshot",
            params=params,
            result=shot.summary,
            seconds=round(time.monotonic() - started, 3),
        )
        return [shot.summary, Image(data=shot.data, format=shot.format)]

    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Requests come with the tailnet name in Host. The token protects from
        # web pages as well.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
    return BearerAuth(app, token, journal)
