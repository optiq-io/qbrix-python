"""Converters between the loop service's protobuf messages and the dict shapes
the SDK's Pydantic models consume.

Explicit converters, not ``json_format.MessageToDict``, so that empty strings,
optional sub-messages and Struct numbers are handled in one place.
"""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from typing import Any

from google.protobuf import json_format

from qbrix._transport._grpc._proto import loop_pb2


def unstruct(value: Any) -> Any:
    """Restore whole floats to ints: a Struct carries every number as a double."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: unstruct(v) for k, v in value.items()}
    if isinstance(value, list):
        return [unstruct(v) for v in value]
    return value


def loop_select_request(body: dict[str, Any]) -> loop_pb2.SelectRequest:
    context = body.get("context") or {}
    req = loop_pb2.SelectRequest(
        loop=body["loop"], context=loop_pb2.Context(unit=context.get("unit", ""))
    )
    properties = context.get("properties")
    if properties is not None:
        req.context.properties.update(properties)
    return req


def loop_select_to_dict(r: loop_pb2.SelectResponse) -> dict[str, Any]:
    return {
        "option": {
            "key": r.option.key,
            "name": r.option.name,
            "config": unstruct(json_format.MessageToDict(r.option.config)),
        },
        "request_id": r.request_id or None,
        "reason": r.reason,
    }


def loop_outcome_request(body: dict[str, Any]) -> loop_pb2.OutcomeRequest:
    req = loop_pb2.OutcomeRequest(
        request_id=body["request_id"],
        value=float(body["value"]),
        id=body.get("id") or "",
    )
    at = body.get("at")
    if at is not None:
        dt = datetime.fromisoformat(at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        req.at.FromDatetime(dt)
    return req


def loop_outcome_to_dict(r: loop_pb2.OutcomeResponse) -> dict[str, Any]:
    return {"id": r.id, "at": r.at.ToDatetime(tzinfo=timezone.utc).isoformat()}


__all__ = [
    "loop_outcome_request",
    "loop_outcome_to_dict",
    "loop_select_request",
    "loop_select_to_dict",
    "unstruct",
]
