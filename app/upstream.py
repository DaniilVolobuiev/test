import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ValidationError
from starlette.types import Receive, Scope, Send

from app.config import settings

logger = logging.getLogger(__name__)

# The body is relayed as raw bytes, so the headers describing it must be relayed too.
STREAM_HEADERS = ("content-type", "content-length", "content-encoding")


def make_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.upstream_url,
        timeout=httpx.Timeout(settings.read_timeout, connect=settings.connect_timeout),
        transport=transport,
    )


def get_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.client


async def fetch(client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    response = await client.request(method, url, **kwargs)
    response.raise_for_status()
    return response


async def fetch_model[M: BaseModel](
    client: httpx.AsyncClient, model: type[M], method: str, url: str, **kwargs: Any
) -> M:
    response = await fetch(client, method, url, **kwargs)
    try:
        return model.model_validate_json(response.content)
    except ValidationError as exc:
        raise httpx.DecodingError("unexpected upstream payload", request=response.request) from exc


class RelayResponse(StreamingResponse):
    """Relays an open upstream response and always closes it, even if the client disconnects."""

    def __init__(self, upstream: httpx.Response, first: bytes, rest: AsyncIterator[bytes]) -> None:
        headers = {name: upstream.headers[name] for name in STREAM_HEADERS if name in upstream.headers}
        headers.setdefault("content-type", "application/octet-stream")
        super().__init__(prepend(first, rest), headers=headers)
        self.upstream = upstream

    async def stream_response(self, send: Send) -> None:
        try:
            await super().stream_response(send)
        except httpx.HTTPError as exc:
            # The status is already sent. Returning without the final body message makes the server
            # drop the connection, so the client sees an incomplete body rather than a valid short one.
            logger.warning("upstream failed mid-stream: %s: %r", self.upstream.url, exc)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.upstream.aclose()


async def prepend(first: bytes, rest: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    if first:
        yield first
    async for chunk in rest:
        yield chunk


async def open_stream(client: httpx.AsyncClient, url: str) -> RelayResponse:
    """Wait for the first chunk before responding, so earlier failures still become 502/504."""
    response = await client.send(client.build_request("GET", url), stream=True)
    try:
        if not response.is_success:
            response.raise_for_status()
        chunks = response.aiter_raw()
        first = await anext(chunks, b"")
    except BaseException:
        await response.aclose()
        raise
    return RelayResponse(response, first, chunks)


async def handle_upstream_error(_: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, httpx.TimeoutException):
        return JSONResponse({"detail": "upstream timeout"}, status_code=504)
    if isinstance(exc, httpx.HTTPStatusError):
        return JSONResponse({"detail": f"upstream returned {exc.response.status_code}"}, status_code=502)
    if isinstance(exc, httpx.TransportError):
        return JSONResponse({"detail": "upstream unavailable"}, status_code=502)
    return JSONResponse({"detail": "bad upstream response"}, status_code=502)
