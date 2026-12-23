from __future__ import annotations

from datetime import datetime
from datetime import timezone
from unittest.mock import patch

import pytest

pytest.importorskip("grpc", reason="install qbrix[grpc] to run gRPC tests")

import grpc

from qbrix._transport._grpc import GRPCTransport
from qbrix._transport._grpc._client import _is_tls
from qbrix._transport._grpc._proto import loop_pb2
from qbrix.model.decision import Decision
from qbrix.model.decision import Option
from tests.test_grpc_errors import _FakeRpcError

pytestmark = pytest.mark.grpc


class TestTransportConstruction:
    def test_target_strips_grpc_scheme(self) -> None:
        from qbrix._transport._grpc import GRPCTransport

        with patch("qbrix._transport._grpc._client.grpc.insecure_channel"):
            t = GRPCTransport(base_url="grpc://qbrix.io:50050", api_key="optiq_test")
        assert t._target == "qbrix.io:50050"
        assert t._use_tls is False

    def test_grpcs_scheme_picks_tls(self) -> None:
        from qbrix._transport._grpc import GRPCTransport

        with (
            patch("qbrix._transport._grpc._client.grpc.secure_channel"),
            patch("qbrix._transport._grpc._client.grpc.ssl_channel_credentials"),
        ):
            t = GRPCTransport(base_url="grpcs://qbrix.io:443", api_key="optiq_test")
        assert t._target == "qbrix.io:443"
        assert t._use_tls is True

    def test_explicit_tls_flag(self) -> None:
        from qbrix._transport._grpc import GRPCTransport

        with (
            patch("qbrix._transport._grpc._client.grpc.secure_channel"),
            patch("qbrix._transport._grpc._client.grpc.ssl_channel_credentials"),
        ):
            t = GRPCTransport(
                base_url="qbrix.io:443", api_key="optiq_test", grpc_use_tls=True
            )
        assert t._use_tls is True

    def test_metadata_includes_api_key_and_user_agent(self, grpc_client) -> None:
        meta = dict(grpc_client._metadata())
        assert meta["x-api-key"] == "optiq_test_key"
        assert meta["user-agent"].startswith("qbrix-python/")

    def test_metadata_omits_api_key_when_absent(self) -> None:
        from qbrix._transport._grpc import GRPCTransport

        with patch("qbrix._transport._grpc._client.grpc.insecure_channel"):
            t = GRPCTransport(base_url="localhost:50050")
        meta = dict(t._metadata())
        assert "x-api-key" not in meta


class TestLoopViaGRPC:
    def test_select_and_outcome(self, grpc_client) -> None:
        from qbrix.resource.decision import DecisionResource

        resp = loop_pb2.SelectResponse(
            option=loop_pb2.Option(key="bold", name="Bold"),
            request_id="req_signed_xyz",
            reason="live",
        )
        resp.option.config.update({"headline": "Pay now", "size": 3})
        grpc_client._loop_stub.Select.return_value = resp
        accepted = loop_pb2.OutcomeResponse(id="evt-1")
        accepted.at.FromMilliseconds(1_793_014_200_000)
        grpc_client._loop_stub.Outcome.return_value = accepted

        resource = DecisionResource(grpc_client)
        decision = resource.select(
            "checkout-headline", {"unit": "u_1", "properties": {"plan": "pro"}}
        )
        assert decision == Decision(
            option=Option(
                key="bold", name="Bold", config={"headline": "Pay now", "size": 3}
            ),
            request_id="req_signed_xyz",
            reason="live",
        )
        outcome = resource.outcome(decision.request_id, 1)
        assert outcome is not None and outcome.id == "evt-1"
        assert outcome.at == datetime(2026, 10, 26, 11, 30, tzinfo=timezone.utc)

        select_req = grpc_client._loop_stub.Select.call_args.args[0]
        assert select_req.loop == "checkout-headline"
        assert select_req.context.unit == "u_1"
        assert select_req.context.properties["plan"] == "pro"
        outcome_req = grpc_client._loop_stub.Outcome.call_args.args[0]
        assert outcome_req.request_id == "req_signed_xyz"
        assert outcome_req.value == 1.0
        assert len(outcome_req.id) == 32

    def test_draft_has_no_request_id(self, grpc_client) -> None:
        from qbrix.resource.decision import DecisionResource

        grpc_client._loop_stub.Select.return_value = loop_pb2.SelectResponse(
            option=loop_pb2.Option(key="control", name="Control"), reason="draft"
        )
        decision = DecisionResource(grpc_client).select("l", {"unit": "u"})
        assert decision.request_id is None
        assert decision.reason == "draft"

    @pytest.mark.parametrize(
        "code",
        [
            grpc.StatusCode.UNAVAILABLE,
            grpc.StatusCode.DEADLINE_EXCEEDED,
            grpc.StatusCode.RESOURCE_EXHAUSTED,
            grpc.StatusCode.INTERNAL,
        ],
    )
    def test_unreachable_returns_offline_option(self, grpc_client, code) -> None:
        from qbrix.resource.decision import DecisionResource

        grpc_client._loop_stub.Select.side_effect = _FakeRpcError(code, "down")
        decision = DecisionResource(grpc_client).select(
            "l", {"unit": "u"}, {"offline": {"key": "control"}}
        )
        assert decision == Decision(
            option=Option(key="control"), request_id=None, reason="offline"
        )

    def test_unknown_loop_raises(self, grpc_client) -> None:
        from qbrix.exception import NotFoundError
        from qbrix.resource.decision import DecisionResource

        grpc_client._loop_stub.Select.side_effect = _FakeRpcError(
            grpc.StatusCode.NOT_FOUND, "no loop with the key or id 'nope'"
        )
        with pytest.raises(NotFoundError, match="no loop with the key or id 'nope'"):
            DecisionResource(grpc_client).select(
                "nope", {"unit": "u"}, {"offline": {"key": "control"}}
            )

    def test_invalid_outcome_raises_with_the_rule(self, grpc_client) -> None:
        from qbrix.exception import BadRequestError
        from qbrix.resource.decision import DecisionResource

        grpc_client._loop_stub.Outcome.side_effect = _FakeRpcError(
            grpc.StatusCode.INVALID_ARGUMENT, "a conversion is 0 or 1, got 2"
        )
        with pytest.raises(BadRequestError, match="a conversion is 0 or 1, got 2"):
            DecisionResource(grpc_client).outcome("tok", 2)

    def test_retried_outcome_sends_the_same_id(self) -> None:
        from unittest.mock import MagicMock

        from qbrix._transport._grpc import GRPCTransport
        from qbrix.resource.decision import DecisionResource

        with (
            patch("qbrix._transport._grpc._client.grpc.insecure_channel"),
            patch("qbrix._transport._grpc._client.time.sleep"),
        ):
            client = GRPCTransport(
                api_key="optiq_test", base_url="localhost:50050", max_retries=1
            )
            client._loop_stub = MagicMock()
            client._loop_stub.Outcome.side_effect = [
                _FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down"),
                loop_pb2.OutcomeResponse(id="evt-1"),
            ]
            DecisionResource(client).outcome("tok", 1)
        first, second = client._loop_stub.Outcome.call_args_list
        assert first.args[0].id == second.args[0].id


@pytest.mark.asyncio
class TestAsyncLoopViaGRPC:
    async def test_select(self, async_grpc_client) -> None:
        from unittest.mock import AsyncMock

        from qbrix.resource.decision import AsyncDecisionResource

        resp = loop_pb2.SelectResponse(
            option=loop_pb2.Option(key="bold", name="Bold"),
            request_id="req",
            reason="live",
        )
        resp.option.config.update({"size": 3})
        async_grpc_client._loop_stub.Select = AsyncMock(return_value=resp)
        decision = await AsyncDecisionResource(async_grpc_client).select(
            "l", {"unit": "u"}
        )
        assert decision.option is not None and decision.option.config == {"size": 3}
        assert decision.request_id == "req"

    async def test_unreachable_returns_offline_option(self, async_grpc_client) -> None:
        from unittest.mock import AsyncMock

        from qbrix.resource.decision import AsyncDecisionResource

        async_grpc_client._loop_stub.Select = AsyncMock(
            side_effect=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down")
        )
        decision = await AsyncDecisionResource(async_grpc_client).select(
            "l", {"unit": "u"}
        )
        assert decision == Decision(option=None, request_id=None, reason="offline")


class TestHTTPOnlyResourceGuards:
    def test_runtime_raises_on_grpc_transport(self, grpc_client) -> None:
        from qbrix.resource.runtime import RuntimeResource

        resource = RuntimeResource(grpc_client)
        with pytest.raises(NotImplementedError) as exc:
            resource.redis_health()
        assert "runtime" in str(exc.value).lower()


class TestRetryLogic:
    def test_unavailable_retries_then_succeeds(self) -> None:
        from unittest.mock import MagicMock

        from qbrix._transport._grpc import GRPCTransport
        from qbrix.resource.decision import DecisionResource

        with (
            patch("qbrix._transport._grpc._client.grpc.insecure_channel"),
            patch("qbrix._transport._grpc._client.time.sleep"),
        ):
            client = GRPCTransport(
                api_key="optiq_test",
                base_url="localhost:50050",
                max_retries=2,
                retry_base_delay=0.0,
            )
            client._loop_stub = MagicMock()
            client._loop_stub.Outcome.side_effect = [
                _FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down"),
                _FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down"),
                loop_pb2.OutcomeResponse(id="evt-1"),
            ]
            outcome = DecisionResource(client).outcome("tok", 1)
        assert outcome is not None and outcome.id == "evt-1"
        assert client._loop_stub.Outcome.call_count == 3

    def test_not_found_does_not_retry(self) -> None:
        from unittest.mock import MagicMock

        from qbrix._transport._grpc import GRPCTransport
        from qbrix.exception import NotFoundError
        from qbrix.resource.decision import DecisionResource

        with patch("qbrix._transport._grpc._client.grpc.insecure_channel"):
            client = GRPCTransport(
                api_key="optiq_test", base_url="localhost:50050", max_retries=3
            )
        client._loop_stub = MagicMock()
        client._loop_stub.Outcome.side_effect = _FakeRpcError(
            grpc.StatusCode.NOT_FOUND, "missing"
        )
        with pytest.raises(NotFoundError):
            DecisionResource(client).outcome("tok", 1)
        assert client._loop_stub.Outcome.call_count == 1


@pytest.mark.parametrize(
    "base_url, use_tls, expected",
    [
        ("qbrix.io:443", None, True),
        ("10.0.0.5:50050", None, True),
        ("localhost:50050", None, False),
        ("127.0.0.1:50050", None, False),
        ("[::1]:50050", None, False),
        ("grpc://proxy:50050", None, False),
        ("http://proxy:50050", None, False),
        ("grpcs://localhost:50050", None, True),
        ("proxy:50050", False, False),
        ("grpc://proxy:50050", True, True),
    ],
)
def test_tls_is_the_default_for_another_host(base_url, use_tls, expected):
    assert _is_tls(base_url, use_tls) is expected


@pytest.mark.parametrize(
    "base_url, warns",
    [
        ("grpc://proxy:50050", True),
        ("grpc://localhost:50050", False),
        ("grpcs://proxy:50050", False),
    ],
)
def test_a_key_sent_in_the_clear_to_another_host_is_warned_about(
    base_url, warns, caplog
):
    GRPCTransport(base_url=base_url, api_key="optiq_test").close()

    assert ("without tls" in caplog.text) is warns
