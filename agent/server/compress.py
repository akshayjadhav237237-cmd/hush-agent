"""Compress text responses (JSON, HTML, JS, CSS) but not images, videos or zip files, which are already compressed."""

from __future__ import annotations

from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".woff", ".woff2", ".zip", "/download")


class SelectiveGZip:
    """GZip for responses worth compressing; everything else passes straight through."""

    def __init__(self, app: ASGIApp, minimum_size: int = 1024, compresslevel: int = 5) -> None:
        self._plain = app
        self._gzip = GZipMiddleware(app, minimum_size=minimum_size, compresslevel=compresslevel)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not str(scope.get("path", "")).lower().endswith(SKIP_SUFFIXES):
            await self._gzip(scope, receive, send)
        else:
            await self._plain(scope, receive, send)
