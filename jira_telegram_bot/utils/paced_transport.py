"""Sends request bodies in small pieces, because the route to Telegram drops bursts."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

import httpx
from telegram.request import HTTPXRequest

TELEGRAM_TIMEOUTS = {"connect_timeout": 20, "read_timeout": 30, "write_timeout": 30, "pool_timeout": 20}
PIECE_BYTES = 1000
PAUSE_SECONDS = 0.05
MAX_PACED_BYTES = 100_000


class PacedBody(httpx.AsyncByteStream):
    """A body that leaves one piece at a time."""

    def __init__(self, content: bytes) -> None:
        """Keep the content.

        Args:
            content: The whole body.
        """
        self._content = content

    async def __aiter__(self) -> AsyncIterator[bytes]:
        """Yield the pieces with a pause between them."""
        for start in range(0, len(self._content), PIECE_BYTES):
            if start:
                await asyncio.sleep(PAUSE_SECONDS)
            yield self._content[start : start + PIECE_BYTES]


class PacedTransport(httpx.AsyncHTTPTransport):
    """Measured on 2026-12-30 from this network, for bodies of 2.5 and 5 kB.

    Sent at once, 6 of 10 never arrived and ended in a read timeout; in
    pieces, 10 of 10 did. Reminders with four or more tickets were lost to
    this, while short messages fit in one packet and got through.
    """

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Send a request, in pieces when it would not fit in one packet.

        Args:
            request: The request.

        Returns:
            The response.
        """
        if PIECE_BYTES < int(request.headers.get("Content-Length", 0)) <= MAX_PACED_BYTES:
            request.stream = PacedBody(await request.aread())
        return await super().handle_async_request(request)


def telegram_request() -> HTTPXRequest:
    """Create the connection a bot sends through.

    Returns:
        A request object for ``Bot`` or ``Application.builder().request()``.
    """
    return HTTPXRequest(**TELEGRAM_TIMEOUTS, httpx_kwargs={"transport": PacedTransport()})
