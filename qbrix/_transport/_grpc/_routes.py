"""Route table mapping (HTTP method, path) → gRPC handler name.

The SDK's resources call ``self._client.post("/api/v1/select", ...)`` and the
gRPC transport translates that to the matching ``LoopService`` RPC in
``../qbrix/proto/loop.proto``.

Paths outside this table raise ``NotImplementedError`` — they are HTTP-only
because ``loop.proto`` doesn't expose them. See ``_HTTP_ONLY`` for the ones
that get a named, actionable message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern[str]
    handler: str


def _r(method: str, regex: str, handler: str) -> Route:
    return Route(method=method, pattern=re.compile(regex), handler=handler)


# Order is irrelevant — patterns are mutually exclusive by anchoring (^…$).
ROUTES: tuple[Route, ...] = (
    _r("POST", r"^/api/v1/select$", "loop_select"),
    _r("POST", r"^/api/v1/outcome$", "loop_outcome"),
)


# Friendly names for the HTTP-only routes, used when raising
# NotImplementedError: paths the proxy serves over HTTP with no loop.proto RPC.
_HTTP_ONLY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^/api/v1/runtime/"), "the runtime resource"),
    (re.compile(r"^/api/v1/track$"), "track()"),
)


class GRPCRouteNotImplementedError(NotImplementedError):
    """Raised when a resource calls a path that has no loop.proto RPC."""


def match(method: str, path: str) -> tuple[str, dict[str, str]]:
    """Return (handler_name, path_params) for the given (method, path).

    Raises ``GRPCRouteNotImplementedError`` if the route is HTTP-only or
    unknown. The error message names the resource family so callers can fix
    their code (use HTTP transport, or open the relevant proto ticket).
    """
    method_upper = method.upper()
    for route in ROUTES:
        if route.method != method_upper:
            continue
        m = route.pattern.match(path)
        if m is not None:
            return route.handler, m.groupdict()

    for pattern, name in _HTTP_ONLY:
        if pattern.match(path):
            raise GRPCRouteNotImplementedError(
                f"{name} is HTTP-only; loop.proto does not expose it. "
                f"Construct Qbrix with transport='http' or install qbrix[http]."
            )

    raise GRPCRouteNotImplementedError(f"no gRPC route for {method_upper} {path}")


__all__ = ["GRPCRouteNotImplementedError", "ROUTES", "Route", "match"]
