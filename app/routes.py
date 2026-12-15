import json
import re
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Body, Depends, Path, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from app.models import ErrorResponse, PatchedGet, PostResult
from app.upstream import fetch, fetch_model, get_client, open_stream

Client = Annotated[httpx.AsyncClient, Depends(get_client)]

SO_WORD = re.compile(r"\b(so)\b", re.IGNORECASE)

STREAM_HEADERS = ("content-type", "content-length", "content-encoding")

router = APIRouter(responses={502: {"model": ErrorResponse}, 504: {"model": ErrorResponse}})


@router.get("/get")
async def get(request: Request, client: Client) -> PatchedGet:
    result = await fetch_model(client, PatchedGet, "GET", "/get", params=request.query_params.multi_items())
    result.patched = True
    return result


@router.post("/post")
async def post(client: Client, body: Annotated[Any, Body()]) -> PostResult:
    # A form needs named fields, so non-object JSON is sent under a single "json" field.
    fields = body if isinstance(body, dict) else {"json": body}
    form = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in fields.items()}
    return await fetch_model(client, PostResult, "POST", "/post", data=form)


@router.get("/html", response_class=HTMLResponse)
async def html(client: Client) -> HTMLResponse:
    response = await fetch(client, "GET", "/html")
    return HTMLResponse(SO_WORD.sub(r"#\1#", response.text))


@router.get("/stream/{n}", response_class=StreamingResponse)
async def stream(client: Client, n: Annotated[int, Path(ge=0, le=1_000_000)]) -> StreamingResponse:
    return await open_stream(client, f"/stream-bytes/{n}")
