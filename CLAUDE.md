# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

Python SDK for the Qbrix distributed computing platform — a multi-armed bandit system for site variant optimisation. The SDK wraps the Qbrix proxy service HTTP API (`proxysvc`), providing typed sync and async clients for the request path on loops (`select`, `outcome`, `track`, `track_many`) and the runtime health checks. From 0.4.0 it needs a qbrix server at 0.3.0 or later; pools, experiments, gates, policies and the old `qbrix-mcp` server were removed. Releases come from `main` through release-please.

The upstream proxy service lives at `../qbrix/svc/proxy` — consult it for API endpoint behavior and request/response shapes. HTTP routes are under `src/proxysvc/transport/http/router/`, gRPC under `src/proxysvc/transport/grpc/`, and per-domain schemas under `src/proxysvc/mod/<domain>/`.

## Commands

```bash
# Install dependencies (uses uv, not pip)
uv sync

# Run all tests
uv run pytest

# Run a single test file
uv run pytest tests/test_resource_decision.py

# Run a single test by name
uv run pytest tests/test_resource_decision.py -k "test_select"

# Run only unit tests
uv run pytest -m unit

# Run with coverage
uv run pytest --cov=qbrix

# Format
uv run black .

# Type checking (package is PEP 561 typed)
uv run mypy qbrix/
```

## Architecture

The SDK follows a layered client → transport → resource → model pattern, with sync and async variants throughout.

### Client Layer (`_client.py`)

```
Qbrix / AsyncQbrix                       ← public entry points (users import these)
    ↓ composes (transport= kwarg)
Transport / AsyncTransport               ← protocol in _transport/_base.py
    ↓ implemented by
HTTPTransport          GRPCTransport     ← _transport/_http/, _transport/_grpc/
    ↓ wraps                ↓ wraps
httpx.Client           grpc.Channel
```

`Qbrix`/`AsyncQbrix` hold a transport via **composition** (`self._transport`) and delegate the HTTP-shaped verb interface (`get`/`post`/`put`/`patch`/`delete`/`request`) to it. They expose resources as `@cached_property` — lazily instantiated on first access.

Transport is chosen by `Qbrix(transport="http"|"grpc")`, falling back to the `QBRIX_TRANSPORT` env var, then the `base_url` scheme (`grpc://`/`grpcs://` → gRPC), then HTTP. The factory in `_client.py` lazy-imports the transport module so HTTP-only users never need `grpcio` (and vice versa); a missing extra raises a clear `ImportError`.

`qbrix/_base_client.py` is a back-compat shim re-exporting `SyncAPIClient`/`AsyncAPIClient` as aliases of `HTTPTransport`/`AsyncHTTPTransport`.

### Transport Layer (`_transport/`)

Both transports satisfy the `Transport`/`AsyncTransport` protocol (`_transport/_base.py`) — an HTTP-shaped verb interface. Resources call `self._client.post("/api/v1/select", ...)` and never know which wire format is active.

- **HTTP** (`_transport/_http/_client.py`): httpx-based; retry loop, `_make_status_error`, header construction.
- **gRPC** (`_transport/_grpc/`): `_routes.py` maps `(method, path)` → a `LoopService` RPC (`Select`, `Outcome`); `_handlers.py` builds proto requests + converts responses; `_convert.py` holds explicit proto↔dict converters; `_error.py` maps `grpc.StatusCode` → the same `QbrixAPIError` subclasses. Paths with no proto RPC raise `NotImplementedError` — see `_HTTP_ONLY` in `_routes.py` for the HTTP-only set (`/api/v1/runtime/*`, `track()`).
- **Vendored protos** (`_transport/_grpc/_proto/`): generated `*_pb2.py`/`.pyi` from `../qbrix/proto/{common,loop}.proto`. Regenerate with `make proto` (or `bash bin/regen_protos.sh`); committed to git, never hand-edited.

### Resource Layer (`resource/`)

Each resource file defines both sync and async variants (`DecisionResource`/`AsyncDecisionResource`, `RuntimeResource`/`AsyncRuntimeResource`). Resources hold a reference to the client and delegate calls through `_get`, `_post`, `_put`, `_patch`, `_delete` helpers from `SyncAPIResource`/`AsyncAPIResource`. The resource layer is transport-agnostic — it predates gRPC and was not modified when gRPC was added.

**`cast_to` pattern:** Resource methods pass `cast_to=ModelClass` to the client's `request()` method, which calls `ModelClass.model_validate(data)` on the JSON response. Methods that don't need a response model (like `delete`) omit `cast_to`.

**Dual input types:** Resource methods accept both Pydantic models and raw dicts (e.g., `context: Context | dict`, `settings: Settings | dict`). Serialization uses `isinstance` checks.

### Model Layer (`model/`)

All models are Pydantic v2 `BaseModel` subclasses. Request models (e.g., `Context`, `Settings`, `TrackEvent`) and response models (e.g., `Decision`, `Outcome`, `Tracked`, `TrackResult`) are separate classes.

### Config (`_config.py`)

`QbrixConfig` extends `pydantic-settings.BaseSettings` with `env_prefix="QBRIX_"`. Resolution order: constructor kwargs → env vars (`QBRIX_API_KEY`, `QBRIX_BASE_URL`, etc.) → defaults. The `BaseClient.__init__` filters out `None` kwargs before passing to `QbrixConfig` so that env vars aren't shadowed by explicit `None`. HTTP-specific fields: `http2`, `max_connections`, `max_keepalive_connections`. gRPC-specific fields: `grpc_keepalive_time_ms`, `grpc_keepalive_timeout_ms`, `grpc_use_tls` (unset: TLS except for loopback hosts and `http://` / `grpc://` URLs).

### Error Handling (`exception.py`)

HTTP: `BaseClient._make_status_error()` parses JSON response for `detail` and `context` fields, maps status codes via `STATUS_CODE_TO_EXCEPTION` dict. `RateLimitedError` parses the `Retry-After` header. gRPC: `_transport/_grpc/_error.py` maps `grpc.StatusCode` → the same exception classes, synthesizing an HTTP-equivalent `status_code`, and pulls `retry-after` from trailing metadata. Both unknown HTTP codes and unknown gRPC statuses fall back to `QbrixAPIError`. Network/deadline errors map to `QbrixConnectionError`/`QbrixTimeoutError`.

## Proxy API Reference

The SDK targets these proxy endpoints (all under `/api/v1`):

- **Request path:** `POST /select`, `POST /outcome`, `POST /track`
- **Runtime:** `GET /runtime/{redis,motor,cortex}/health`

### Request Path (select / outcome)

1. `client.select(loop, context, settings)` → `POST /select` `{loop, context: {unit, properties}}` → `Decision{option{key, name, config}, request_id | None, reason}`. Over gRPC it is `qbrix.loop.LoopService/Select`; an empty `request_id` becomes `None` and `unstruct` restores whole floats in `config` to ints, so both transports return the same `Decision`.
2. `context.unit` is validated locally (non-blank, ≤ 256 chars) before any call.
3. Connection errors, timeouts, 429 and 5xx (gRPC `UNAVAILABLE`, `DEADLINE_EXCEEDED`, `RESOURCE_EXHAUSTED`, `INTERNAL`) return `settings.offline` with reason `offline` and no `request_id` — never raise. 4xx caller errors raise.
4. `client.outcome(request_id, value, id=, at=)` → `POST /outcome` (202 `{id, at}`) / `LoopService/Outcome`. `None` request_id sends nothing. The SDK mints `id` once per call, so transport retries reuse it; `at` goes as ISO 8601 (HTTP) or a `Timestamp` (gRPC).
5. `client.track(metric, value, decisions=, unit=, id=, at=)` → `POST /track` single-event body (202 `{id, at, credited}`, `credited` null for a unit event). No decisions (an empty token counts as none) and no unit sends nothing. HTTP-only: the proxy has no gRPC `Track`. Refusals raise with `QbrixAPIError.code` set (`METRIC_NOT_FOUND` 404, `INVALID_DECISIONS` / `INVALID_OUTCOME` 400).
6. `client.track_many(events)` → `POST /track` `{events: [...]}` in chunks of `TRACK_BATCH_MAX` (500, the proxy's cap), sequentially. Returns `list[TrackResult | None]` in input order; a per-event `error {code, detail}` becomes the typed exception `track` would raise, and a chunk that fails as a whole puts its exception on each of its events. Ids are minted before sending so every result carries the id that was sent.

## Commands (gRPC)

```bash
# Regenerate vendored gRPC stubs from ../qbrix/proto
make proto                # or: bash bin/regen_protos.sh

# Verify vendored stubs are current (CI check)
make proto-check

# Live select/outcome smoke on HTTP+gRPC, sync+async, against a qbrix server
QBRIX_API_KEY=optiq_xxx uv run python bin/smoke_dual_transport.py
```

## Testing Patterns

HTTP tests use a `MockSyncClient`/`MockAsyncClient` infrastructure (in `conftest.py`) that subclasses the real API client and replaces the httpx client with a mock. Use `mock_client.enqueue({...})` to stage responses and `mock_client.calls[n]` to assert request method/path/body.

gRPC tests use the `grpc_client`/`async_grpc_client` fixtures — a `GRPCTransport` with the channel patched out and `_loop_stub` swapped for a `MagicMock`. Stage proto responses via `grpc_client._loop_stub.<RpcName>.return_value = ...`. gRPC test modules start with `pytest.importorskip("grpc")` and carry the `grpc` marker.

Async tests use `@pytest.mark.asyncio` on the class. Test markers: `unit`, `integration`, `slow`, `grpc`.

## Conventions

- Internal modules are prefixed with `_` (e.g., `_base_client.py`, `_config.py`, `_client.py`)
- Public API surface is defined in `__init__.py` — keep it updated when adding models/exceptions
- Python ≥ 3.10 required (uses `X | Y` union syntax)
- Runtime deps: `click`, `pydantic`, `pydantic-settings` core; `httpx` via the `[http]` extra, `grpcio`+`protobuf` via `[grpc]`, both via `[all]`
- Dev deps: `pytest`, `pytest-asyncio`, `pytest-mock`, `pytest-cov`, `black`, `pre-commit`, plus `qbrix[all]`
- Never hand-edit `qbrix/_transport/_grpc/_proto/` — regenerate with `make proto`

## Writing

Docs, READMEs, release notes, changelog lines, pull request text and page copy
follow [qbrix's writing guide](https://github.com/optiq-io/qbrix/blob/main/WRITING.md).
In short:

- Say who acts. Use the passive only when the actor doesn't matter.
- Call the reader "you". For what the product does, "qbrix" is the subject.
- Keep "we" for our own news and choices, and for a mistake we own.
- Present tense, and instructions for steps.
- Be exact with numbers, defaults and limits. Claim only what we can show.
- No hype, no "simply" or "just", no exclamation marks. Short sentences.
- Sentence case in headings.
