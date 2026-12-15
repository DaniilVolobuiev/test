import gzip
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from tests.conftest import gateway


async def test_get_patches_and_forwards_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/get"
        return httpx.Response(200, json={"args": dict(request.url.params)})

    async with gateway(handler) as client:
        response = await client.get("/get", params={"foo": "bar"})

    assert response.status_code == 200
    assert response.json() == {"args": {"foo": "bar"}, "patched": True}


async def test_post_returns_form_and_origin() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        form = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(200, json={"form": form, "origin": "1.2.3.4", "json": None})

    async with gateway(handler) as client:
        response = await client.post("/post", json={"a": "b", "n": [1]})

    assert response.json() == {"form": {"a": "b", "n": json.dumps([1])}, "origin": "1.2.3.4"}


@pytest.mark.parametrize("body", [[1, "привіт"], "text", 5, False, None])
async def test_post_accepts_non_object_json(body: object) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        form = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(200, json={"form": form, "origin": "1.2.3.4"})

    async with gateway(handler) as client:
        response = await client.post("/post", content=json.dumps(body), headers={"content-type": "application/json"})

    assert response.status_code == 200
    expected = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    assert response.json()["form"] == {"json": expected}


async def test_html_replaces_so() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="So it is, so soft, also so.")

    async with gateway(handler) as client:
        response = await client.get("/html")

    assert response.headers["content-type"].startswith("text/html")
    assert response.text == "#So# it is, #so# soft, also #so#."


@pytest.mark.parametrize(
    ("exc", "status"),
    [(httpx.ConnectError("refused"), 502), (httpx.ReadTimeout("slow"), 504)],
)
@pytest.mark.parametrize("path", ["/get", "/html", "/stream/10"])
async def test_upstream_unavailable(exc: Exception, status: int, path: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise exc

    async with gateway(handler) as client:
        response = await client.get(path)

    assert response.status_code == status


@pytest.mark.parametrize("path", ["/get", "/html", "/stream/10"])
@pytest.mark.parametrize("status", [302, 404, 503])
async def test_upstream_error_status(path: str, status: int) -> None:
    async with gateway(lambda _: httpx.Response(status)) as client:
        response = await client.get(path)

    assert response.status_code == 502
    assert response.json() == {"detail": f"upstream returned {status}"}


async def test_stream_relays_body_headers() -> None:
    raw = gzip.compress(b"payload")
    headers = {"content-type": "application/octet-stream", "content-encoding": "gzip", "content-length": str(len(raw))}

    async def body() -> AsyncIterator[bytes]:
        yield raw

    async with gateway(lambda _: httpx.Response(200, content=body(), headers=headers)) as client:
        response = await client.get("/stream/7")

    assert response.content == b"payload"
    assert {name: response.headers[name] for name in headers} == headers


async def test_upstream_garbage() -> None:
    async with gateway(lambda _: httpx.Response(200, text="nope")) as client:
        response = await client.post("/post", json={})

    assert response.status_code == 502
