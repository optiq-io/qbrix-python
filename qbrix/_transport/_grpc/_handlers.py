"""Per-RPC request builders and response converters for the gRPC transport.

Each handler is ``(build_request, stub_attr, convert_response)``:
  - build_request(body, params, path_params) → proto request message
  - stub_attr: attribute name on ``LoopServiceStub``
  - convert_response(proto_resp, path_params) → dict (Pydantic-shaped)

Splitting this from the transport class itself keeps the sync/async dispatchers
identical except for the actual ``stub.<Method>(...)`` call (sync vs await).
"""

from __future__ import annotations

from typing import Any
from typing import Callable
from typing import NamedTuple

from qbrix._transport._grpc._convert import loop_outcome_request
from qbrix._transport._grpc._convert import loop_outcome_to_dict
from qbrix._transport._grpc._convert import loop_select_request
from qbrix._transport._grpc._convert import loop_select_to_dict


class Handler(NamedTuple):
    build_request: Callable[[dict[str, Any], dict[str, Any], dict[str, str]], Any]
    stub_attr: str
    convert_response: Callable[[Any, dict[str, str]], dict[str, Any] | None]


HANDLERS: dict[str, Handler] = {
    "loop_select": Handler(
        build_request=lambda body, params, pp: loop_select_request(body),
        stub_attr="Select",
        convert_response=lambda resp, pp: loop_select_to_dict(resp),
    ),
    "loop_outcome": Handler(
        build_request=lambda body, params, pp: loop_outcome_request(body),
        stub_attr="Outcome",
        convert_response=lambda resp, pp: loop_outcome_to_dict(resp),
    ),
}


__all__ = ["HANDLERS", "Handler"]
