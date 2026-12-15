# httpbin gateway

An async FastAPI gateway to httpbin.

## Running

```bash
docker compose up --build
```

Service: http://localhost:8000, docs: http://localhost:8000/docs.

Environment variables: `UPSTREAM_URL` (default `http://httpbin:8080`), `CONNECT_TIMEOUT` (3 s), `READ_TIMEOUT` (10 s).

## Tests and linter

```bash
uv sync
uv run pytest
uv run ruff check .
```

## Examples

```bash
curl 'http://localhost:8000/get?foo=bar'
curl -X POST http://localhost:8000/post -H 'Content-Type: application/json' -d '{"name": "kasik", "tags": [1, 2]}'
curl http://localhost:8000/html
curl -N http://localhost:8000/stream/1024 --output -
```

Upstream errors: `502` (unreachable, error status or invalid response), `504` (timeout).
