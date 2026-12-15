from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.routes import router
from app.upstream import handle_upstream_error, make_client


def create_app(transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        async with make_client(transport) as client:
            app.state.client = client
            yield

    app = FastAPI(title="httpbin gateway", lifespan=lifespan)
    app.include_router(router)
    app.add_exception_handler(httpx.HTTPError, handle_upstream_error)
    return app


app = create_app()
