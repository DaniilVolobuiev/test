import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from tests.conftest import gateway, running


def scope(path: str) -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "server": ("test", 80),
        "client": ("test", 1),
    }


async def test_stream_starts_before_upstream_finishes() -> None:
    release = asyncio.Event()

    async def body() -> AsyncIterator[bytes]:
        yield b"first"
        await release.wait()
        yield b"second"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/stream-bytes/11"
        return httpx.Response(200, content=body(), headers={"content-type": "application/octet-stream"})

    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)
        if message.get("body"):
            release.set()

    async def receive() -> dict[str, Any]:
        await asyncio.Event().wait()
        return {}

    async with running(handler) as app:
        await asyncio.wait_for(app(scope("/stream/11"), receive, send), timeout=2)

    start = messages[0]
    assert start["status"] == 200
    assert (b"content-type", b"application/octet-stream") in start["headers"]
    assert b"".join(m.get("body", b"") for m in messages[1:]) == b"firstsecond"


async def test_client_disconnect_closes_upstream() -> None:
    closed = asyncio.Event()

    async def body() -> AsyncIterator[bytes]:
        try:
            while True:
                yield b"x"
                await asyncio.sleep(0.01)
        finally:
            closed.set()

    sent = asyncio.Event()

    async def send(message: dict[str, Any]) -> None:
        if message.get("body"):
            sent.set()

    async def receive() -> dict[str, Any]:
        await sent.wait()
        return {"type": "http.disconnect"}

    async with running(lambda _: httpx.Response(200, content=body())) as app:
        await asyncio.wait_for(app(scope("/stream/100"), receive, send), timeout=2)
        await asyncio.wait_for(closed.wait(), timeout=2)


@pytest.mark.parametrize(("exc", "status"), [(httpx.ReadError("reset"), 502), (httpx.ReadTimeout("slow"), 504)])
async def test_failure_before_first_byte_is_reported(exc: Exception, status: int) -> None:
    async def body() -> AsyncIterator[bytes]:
        raise exc
        yield b""

    async with gateway(lambda _: httpx.Response(200, content=body())) as client:
        response = await client.get("/stream/10")

    assert response.status_code == status


async def test_failure_mid_stream_leaves_response_incomplete(caplog: pytest.LogCaptureFixture) -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b"first"
        raise httpx.ReadError("reset")

    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    async def receive() -> dict[str, Any]:
        await asyncio.Event().wait()
        return {}

    async with running(lambda _: httpx.Response(200, content=body())) as app:
        await asyncio.wait_for(app(scope("/stream/10"), receive, send), timeout=2)

    assert [m.get("body") for m in messages[1:]] == [b"first"]
    assert messages[-1]["more_body"] is True
    assert "upstream failed mid-stream" in caplog.text


async def test_disconnect_before_first_chunk_is_sent_closes_upstream() -> None:
    upstream = httpx.Response(200, content=b"")

    async def body() -> AsyncIterator[bytes]:
        yield b"first"
        yield b"second"

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal upstream
        upstream = httpx.Response(200, content=body())
        return upstream

    async def send(_: dict[str, Any]) -> None:
        raise OSError("client is gone")

    async def receive() -> dict[str, Any]:
        await asyncio.Event().wait()
        return {}

    async with running(handler) as app:
        with pytest.raises(OSError):
            await asyncio.wait_for(app(scope("/stream/10"), receive, send), timeout=2)

    assert upstream.is_closed
