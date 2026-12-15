from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.main import create_app

Handler = Callable[[httpx.Request], httpx.Response]


@asynccontextmanager
async def running(handler: Handler) -> AsyncGenerator[FastAPI]:
    app = create_app(httpx.MockTransport(handler))
    async with app.router.lifespan_context(app):
        yield app


@asynccontextmanager
async def gateway(handler: Handler) -> AsyncGenerator[httpx.AsyncClient]:
    async with running(handler) as app:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
