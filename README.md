<p align="center">
  <img src="https://raw.githubusercontent.com/optiq-io/qbrix/main/asset/logo/svg/readme-banner.svg" alt="qbrix" width="100%">
</p>

<p align="center">
  <strong>Python SDK for qbrix, the open-source decision engine.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"></a>
  <img src="https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/eskinmi/c7d91705ef877065365d0febc49e0ea9/raw/qbrix-coverage.json" alt="Coverage">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/pydantic-v2-e92063?logo=pydantic&logoColor=white" alt="Pydantic v2">
  <img src="https://img.shields.io/badge/transports-HTTP%20%2B%20gRPC-1e88e5" alt="Transports">
</p>


---

> [!NOTE]
> **qbrix-python 0.4 needs a qbrix server at 0.3.0 or later.** Pools, experiments and gates are gone: loops replace them. Upgrading from 0.3? See [Upgrading from 0.3](#upgrading-from-03).

Typed sync and async clients for [qbrix](https://qbrix.io): ask a loop for a decision, and report what happened.

## Installation

```bash
pip install "qbrix[http]"   # HTTP/JSON transport (httpx)
pip install "qbrix[grpc]"   # gRPC transport (grpcio)
pip install "qbrix[all]"    # both
```

## Quick Start

```python
from qbrix import Qbrix

client = Qbrix(api_key="optiq_…", base_url="https://qbrix.example.com")
decision = client.select(
    "checkout-headline",
    context={"unit": "user-1", "properties": {"device": "mobile"}},
    settings={"offline": {"key": "control", "config": {"headline": "Checkout"}}},
)
decision.option.config     # what to render
decision.reason            # "live", "draft", "paused" or "offline"
client.outcome(decision.request_id, 1)
```

- **`select(loop, context, settings=None)`** takes the loop's key or id. `context.unit` says who the decision is for and is required; the SDK checks it before any call. `properties` are what the app knows about the request: device, plan, country. It returns a `Decision(option, request_id, reason)`.
- **`request_id`** is there only when the decision can learn: a live loop. A draft or paused loop answers its fallback without one.
- **`outcome(request_id, value, *, id=None, at=None)`** reports what happened after one decision. The value must fit the loop's metric (a conversion is 0 or 1). A `None` request_id sends nothing, so call it unconditionally. Each call carries an event `id`, minted by the SDK when you don't pass one, so a retried call counts once. `at` is a `datetime` for when it happened; without one, qbrix uses the time it receives the outcome.

## Credit what happens later: `track`

An outcome often happens somewhere else: an order webhook, a payment, a backend job. `track(metric, value, *, decisions=None, unit=None, id=None, at=None)` sends an event for a metric, and qbrix credits the decisions it belongs to.

**To credit an order or a payment**, the browser carries its decisions to your server. With [qbrix-js](https://github.com/optiq-io/qbrix-js), `qbrix.decisions("purchase")` returns the decisions token; put it in the cart, order or payment metadata, and send it from the webhook:

```python
client.track("purchase", 1, decisions=order.metadata.get("qbrix_decisions"), id=order.id)
```

The event credits exactly the decisions in the token whose loop improves the metric, and `Tracked.credited` says how many. Treat the token as opaque: each decision is about 115 characters, so four fit in a 500-character metadata value. See [`examples/webhook.py`](examples/webhook.py).

**For events that never passed through a browser**, send the `unit` the decision was made for. qbrix credits the unit's most recent open decision in each loop that improves the metric, about a minute after the event arrives, so `credited` is `None`:

```python
client.track("revenue", 49, unit=customer_id, at=renewed_at, id=f"renewal-{invoice_id}")
```

With no decisions and no unit, `track` sends nothing and returns `None`, so a webhook whose order carried no token needs no special case. An empty token counts as none. Like `outcome`, each call carries an `id` minted once and kept across retries, and an event qbrix refuses raises: `NotFoundError` for an unknown metric, `BadRequestError` for a token with no valid decision or a value the metric doesn't allow. `e.code` names which (`METRIC_NOT_FOUND`, `INVALID_DECISIONS`, `INVALID_OUTCOME`).

### Jobs and pipelines: `track_many`

```python
from qbrix import TrackEvent

results = client.track_many(
    TrackEvent(metric="revenue", value=r.amount, unit=r.customer, at=r.at, id=r.id)
    for r in renewals
)
for result in results:
    if result is not None and result.error is not None:
        retry_later(result.id, result.error)
```

`track_many` takes `TrackEvent`s or dicts, sends them in requests of up to 500, and returns one `TrackResult(id, at, credited, error)` per event, in order (`None` for an event with neither decisions nor a unit, which isn't sent). One refused event never refuses the rest: its `error` is the exception `track` would raise. A request that fails as a whole, for example because qbrix can't be reached, puts that error on each of its events and the SDK still sends the next request. Every result carries the `id` the SDK sent, so resending a failed event with it counts once. See [`examples/backend_job.py`](examples/backend_job.py).

## When qbrix can't be reached

`select` never raises because qbrix is down; `outcome` and `track` do. On a connection error, a timeout, a 429 or a 5xx (gRPC `UNAVAILABLE`, `DEADLINE_EXCEEDED`), it returns your `offline` option with reason `offline` and no `request_id`, or `option=None` when you gave none. Errors in the call itself still raise, because they are bugs to fix: a missing unit, a bad key (`AuthenticationError`) or an unknown loop (`NotFoundError`, with the server's message).

```python
decision = client.select(
    "checkout-headline",
    context={"unit": "user-1"},
    settings={
        "offline": {"key": "control", "config": {"headline": "Checkout"}},
        "timeout": 0.3,
        "max_retries": 0,
    },
)
```

`settings` keeps the select call on your request path within budget: `timeout` and `max_retries` override the client's for this call only. See [`examples/offline.py`](examples/offline.py).

## Async

```python
from qbrix import AsyncQbrix

async with AsyncQbrix(api_key="optiq_…") as client:
    decision = await client.select("checkout-headline", context={"unit": "user-1"})
    await client.outcome(decision.request_id, 1)
```

## Self-hosted qbrix

qbrix is [open source](https://github.com/optiq-io/qbrix). Run it with the
[self-hosting guide](https://qbrix.io/docs/self-hosting): `bin/selfhost-init` and
`docker compose up -d` from the repository, or the Helm chart. Then register in the
console and create an API key under **Settings → API keys**.

`QBRIX_BASE_URL` is the address of your install, not of the API path: the SDK adds
`/api/...` itself.

| Install | `QBRIX_BASE_URL` |
|---|---|
| Docker Compose quickstart | `http://localhost:8000` (or your `CONSOLE_URL` once it's on a real host) |
| Helm chart | your ingress origin, e.g. `https://qbrix.example.com` |
| Managed hosting | the URL you were given for your deployment |

The compose gateway and the chart's default ingress serve HTTP only, so use `qbrix[http]`.
gRPC needs a direct route to the proxy's gRPC port (`50050`), for example from a
service in the same cluster.

## Transports

The same `Qbrix` client and Pydantic models work over either wire format — only the transport differs:

```python
from qbrix import Qbrix

# HTTP — your install's gateway or ingress
client = Qbrix(transport="http", base_url="http://localhost:8000")

# gRPC — a directly-reachable proxy (local dev shown; or an in-cluster address)
client = Qbrix(transport="grpc", base_url="grpc://localhost:50050")
```

When `transport` is omitted it's resolved in this order: the `transport=` kwarg → the `QBRIX_TRANSPORT` env var → the `base_url` scheme (`grpc://` / `grpcs://` → gRPC) → HTTP.

Over gRPC the channel uses TLS unless the URL says `grpc://` or the host is your own machine, so your API key isn't sent in the clear by accident. Use `grpc://` for a plaintext endpoint inside a private network; the SDK logs a warning when a key travels that way to another host.

gRPC needs a directly-reachable proxy gRPC endpoint. An install served over HTTPS behind a gateway or CDN usually does **not** expose gRPC — use `transport="http"` for it. Reach for gRPC against a local proxy (`grpc://localhost:50050`) or a service deployed alongside the proxy.

The gRPC transport covers `select` and `outcome`. `track`, `track_many` and the `runtime` resource are HTTP-only (the proxy doesn't expose them over gRPC) — calling them on a gRPC client raises `NotImplementedError`. Install `qbrix[all]` and use `transport="http"` if you need it.

## Configuration

Constructor kwargs take priority over environment variables, which take priority over defaults.

```bash
export QBRIX_API_KEY="optiq_xxx"
export QBRIX_BASE_URL="http://localhost:8000"
```

```python
from qbrix import Qbrix

client = Qbrix()  # picks up env vars automatically
```

| Env Var | Default | Description |
|---------|---------|-------------|
| `QBRIX_API_KEY` | `None` | API key (`optiq_xxx`) |
| `QBRIX_BASE_URL` | `http://localhost:8000` | Your install's origin, without `/api` (the compose quickstart's gateway by default) |
| `QBRIX_TRANSPORT` | _(auto)_ | `http` or `grpc` — overrides URL-scheme detection |
| `QBRIX_TIMEOUT` | `5.0` | Request timeout / gRPC deadline (seconds) |
| `QBRIX_MAX_RETRIES` | `0` | Retry count on transient failures (429/5xx, gRPC `UNAVAILABLE`) |

gRPC-only knobs: `QBRIX_GRPC_KEEPALIVE_TIME_MS` (`30000`), `QBRIX_GRPC_KEEPALIVE_TIMEOUT_MS` (`10000`), `QBRIX_GRPC_USE_TLS` (unset).

## Errors

```python
from qbrix import BadRequestError, NotFoundError

try:
    client.outcome(decision.request_id, 2)
except BadRequestError as e:
    print(e.detail)  # "a conversion is 0 or 1, got 2"
```

## Upgrading from 0.3

0.4 speaks to loops, on a qbrix server at 0.3.0 or later. Pools, experiments, gates and policies are gone from qbrix, and from the SDK with them:

- This version removes `client.pool`, `client.experiment`, `client.gate`, `client.policy` and the module-level `qbrix.pool`, `qbrix.experiment`, `qbrix.gate` and `qbrix.policy`, with their models (`Pool`, `Experiment`, `GateConfig`, `Policy`, …). Create and change loops in the console or through your install's MCP server.
- `client.agent.select` and `client.agent.feedback` no longer exist: use `select(loop, context)`, then `track` or `outcome`.
- `client.runtime.stream_size()` no longer exists; the health checks stay.
- The `qbrix-mcp` command and the `qbrix[mcp]` extra no longer exist. Remove `qbrix-mcp` from your MCP clients and connect them to your install's own MCP server at `https://<your install>/mcp` instead: see [MCP server](https://qbrix.io/docs/mcp-server).

## License

[MIT](LICENSE)
