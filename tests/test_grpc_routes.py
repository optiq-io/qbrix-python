from __future__ import annotations

import pytest

pytest.importorskip("grpc", reason="install qbrix[grpc] to run gRPC tests")

from qbrix._transport._grpc._routes import GRPCRouteNotImplementedError
from qbrix._transport._grpc._routes import ROUTES
from qbrix._transport._grpc._routes import match

pytestmark = pytest.mark.grpc


class TestRouteCoverage:
    def test_route_count_matches_loop_proto_rpcs(self) -> None:
        # loop.proto's LoopService exposes Select and Outcome.
        assert len(ROUTES) == 2

    @pytest.mark.parametrize(
        "method,path,expected_handler",
        [
            ("POST", "/api/v1/select", "loop_select"),
            ("POST", "/api/v1/outcome", "loop_outcome"),
        ],
    )
    def test_matching(self, method: str, path: str, expected_handler: str) -> None:
        handler, params = match(method, path)
        assert handler == expected_handler
        assert params == {}

    def test_case_insensitive_method(self) -> None:
        handler, _ = match("post", "/api/v1/select")
        assert handler == "loop_select"

    @pytest.mark.parametrize(
        "method,path,resource",
        [
            ("GET", "/api/v1/runtime/redis/health", "runtime"),
            ("GET", "/api/v1/runtime/motor/health", "runtime"),
            ("POST", "/api/v1/track", "track()"),
        ],
    )
    def test_http_only_paths_raise(self, method: str, path: str, resource: str) -> None:
        with pytest.raises(GRPCRouteNotImplementedError) as exc:
            match(method, path)
        msg = str(exc.value)
        assert resource in msg
        assert "transport='http'" in msg

    @pytest.mark.parametrize(
        "method,path",
        [
            ("GET", "/api/v1/pools"),
            ("POST", "/api/v1/experiments"),
            ("GET", "/api/v1/gates/e1"),
            ("GET", "/api/v1/policies"),
        ],
    )
    def test_retired_paths_have_no_route(self, method: str, path: str) -> None:
        with pytest.raises(GRPCRouteNotImplementedError, match="no gRPC route"):
            match(method, path)

    def test_unknown_path_raises(self) -> None:
        with pytest.raises(GRPCRouteNotImplementedError) as exc:
            match("GET", "/api/v1/nonsense")
        assert "no gRPC route" in str(exc.value)

    def test_wrong_method_for_known_path(self) -> None:
        with pytest.raises(GRPCRouteNotImplementedError):
            match("GET", "/api/v1/select")
