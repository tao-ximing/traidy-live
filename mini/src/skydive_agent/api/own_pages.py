"""Websites are kept out of the local server.

Any page open in a browser can send to 127.0.0.1. Here that would mean: choose where screenshots go, or give the computer orders.
A browser always names the page's origin; programs like the bar name none.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose


class OwnPagesOnly:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin is not None and urlsplit(origin).netloc != headers.get("host"):
                refuse = WebSocketClose(code=1008) if scope["type"] == "websocket" else PlainTextResponse("not for other websites", 403)
                await refuse(scope, receive, send)
                return
        await self.app(scope, receive, send)
