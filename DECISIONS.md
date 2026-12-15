# Decisions

- One shared `httpx.AsyncClient` for the application's lifetime (lifespan): connection pooling, `connect=3s` and `read=10s` timeouts, configurable via env.
- All `httpx.HTTPError`s are handled by a single exception handler: timeout → `504`, everything else → `502`. Invalid JSON or an unexpected schema from upstream is also a `502`, not a `500`.
- `/post`: httpbin only populates `form` for form-encoded bodies, so the JSON object is sent as a form; non-string values are serialized to a JSON string. Any JSON is accepted: arrays, scalars and `null` are sent under a single `json` field.
- `/html`: replacement uses the case-insensitive regex `\bso\b` and preserves the original case (`So` → `#So#`); `also` is left untouched.
- `/stream/{n}`: upstream is opened with `stream=True`, the status is checked and the first chunk awaited before headers are sent, so earlier failures still give `502`/`504`; then `aiter_raw` streams without buffering, relaying the headers that describe the body (`Content-Type`, `Content-Length`, `Content-Encoding`). `n` is limited to `0..1_000_000`.
- Optional item: client disconnects. Starlette cancels the stream, and `RelayResponse` closes the upstream response in `finally` and returns the connection to the pool (covered by a test).
- The upstream in compose is `mccutchen/go-httpbin`.
- Tests: `httpx.MockTransport` instead of the network; streaming is tested at the ASGI level because `ASGITransport` buffers the body.
- Dependencies are managed with `uv`.

Deliberately simplified: no retries, request IDs/structured logs, auth or rate limiting.

For production: retries with backoff for idempotent GETs, a circuit breaker, metrics/tracing, structured logs with request IDs, healthchecks in compose, body size limits, multiple workers.

Time spent: around 40 minutes.
