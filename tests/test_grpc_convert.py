from __future__ import annotations

import pytest

pytest.importorskip("grpc", reason="install qbrix[grpc] to run gRPC tests")

from qbrix._transport._grpc import _convert as convert
from qbrix._transport._grpc._proto import loop_pb2

pytestmark = pytest.mark.grpc


class TestLoop:
    def test_select_request_keeps_property_types(self) -> None:
        req = convert.loop_select_request(
            {
                "loop": "checkout-headline",
                "context": {
                    "unit": "u2",
                    "properties": {"device": "mobile", "cart_value": 62.5},
                },
            }
        )
        assert req.loop == "checkout-headline"
        assert req.context.unit == "u2"
        assert req.context.properties["cart_value"] == pytest.approx(62.5)
        assert req.context.properties["device"] == "mobile"

    def test_select_request_without_properties_leaves_field_unset(self) -> None:
        req = convert.loop_select_request({"loop": "l", "context": {"unit": "u"}})
        assert not req.context.HasField("properties")

    def test_select_response_restores_ints(self) -> None:
        resp = loop_pb2.SelectResponse(
            option=loop_pb2.Option(key="bold", name="Bold"),
            request_id="req_xxx",
            reason="live",
        )
        resp.option.config.update(
            {"headline": "Pay", "size": 3, "ratio": 0.5, "items": [1, 2.5]}
        )
        assert convert.loop_select_to_dict(resp) == {
            "option": {
                "key": "bold",
                "name": "Bold",
                "config": {
                    "headline": "Pay",
                    "size": 3,
                    "ratio": 0.5,
                    "items": [1, 2.5],
                },
            },
            "request_id": "req_xxx",
            "reason": "live",
        }

    def test_select_response_empty_request_id_becomes_none(self) -> None:
        resp = loop_pb2.SelectResponse(
            option=loop_pb2.Option(key="control", name="Control"), reason="draft"
        )
        assert convert.loop_select_to_dict(resp)["request_id"] is None

    def test_outcome_request(self) -> None:
        req = convert.loop_outcome_request(
            {"request_id": "tok", "value": 1, "id": "evt-1"}
        )
        assert req.request_id == "tok"
        assert req.HasField("value") and req.value == 1.0
        assert req.id == "evt-1"
        assert not req.HasField("at")

    def test_outcome_request_sends_zero_value(self) -> None:
        req = convert.loop_outcome_request({"request_id": "tok", "value": 0})
        assert req.HasField("value")
        assert req.id == ""

    def test_outcome_request_at(self) -> None:
        req = convert.loop_outcome_request(
            {"request_id": "tok", "value": 1, "at": "2026-10-26T11:30:00+00:00"}
        )
        assert req.at.ToMilliseconds() == 1_793_014_200_000

    def test_outcome_request_naive_at_is_utc(self) -> None:
        req = convert.loop_outcome_request(
            {"request_id": "tok", "value": 1, "at": "2026-10-26T11:30:00"}
        )
        assert req.at.ToMilliseconds() == 1_793_014_200_000

    def test_outcome_response(self) -> None:
        resp = loop_pb2.OutcomeResponse(id="evt-1")
        resp.at.FromMilliseconds(1_793_014_200_000)
        assert convert.loop_outcome_to_dict(resp) == {
            "id": "evt-1",
            "at": "2026-10-26T11:30:00+00:00",
        }
