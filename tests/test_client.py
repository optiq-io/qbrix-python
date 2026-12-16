from __future__ import annotations

import pytest

from qbrix._client import AsyncQbrix
from qbrix._client import Qbrix
from qbrix.resource.decision import AsyncDecisionResource
from qbrix.resource.decision import DecisionResource
from qbrix.resource.runtime import AsyncRuntimeResource
from qbrix.resource.runtime import RuntimeResource

_RETIRED = ("pool", "experiment", "gate", "policy", "agent")


@pytest.mark.unit
class TestQbrix:
    def test_module_has_no_retired_proxies(self) -> None:
        import qbrix

        assert not any(hasattr(qbrix, name) for name in _RETIRED)

    def test_resource_types(self) -> None:
        client = Qbrix(api_key="optiq_test")
        assert isinstance(client.runtime, RuntimeResource)
        assert isinstance(client._decision, DecisionResource)
        assert not any(hasattr(client, name) for name in _RETIRED)
        client.close()

    def test_cached_property_returns_same_instance(self) -> None:
        client = Qbrix(api_key="optiq_test")
        assert client.runtime is client.runtime
        assert client._decision is client._decision
        client.close()

    def test_config_passthrough(self) -> None:
        client = Qbrix(
            api_key="optiq_xxx",
            base_url="https://api.qbrix.io",
            timeout=5.0,
            max_retries=1,
        )
        assert client._config.api_key == "optiq_xxx"
        assert client._config.base_url == "https://api.qbrix.io"
        assert client._config.timeout == 5.0
        assert client._config.max_retries == 1
        client.close()

    def test_env_var_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("QBRIX_API_KEY", "optiq_env")
        client = Qbrix()
        assert client._config.api_key == "optiq_env"
        client.close()

    def test_context_manager(self) -> None:
        with Qbrix(api_key="optiq_test") as client:
            assert isinstance(client, Qbrix)

    def test_close_idempotent(self) -> None:
        client = Qbrix(api_key="optiq_test")
        client.close()
        client.close()


@pytest.mark.unit
class TestAsyncQbrix:
    def test_resource_types(self) -> None:
        client = AsyncQbrix(api_key="optiq_test")
        assert isinstance(client.runtime, AsyncRuntimeResource)
        assert isinstance(client._decision, AsyncDecisionResource)
        assert not any(hasattr(client, name) for name in _RETIRED)

    def test_config_passthrough(self) -> None:
        client = AsyncQbrix(
            api_key="optiq_xxx",
            base_url="https://api.qbrix.io",
        )
        assert client._config.api_key == "optiq_xxx"
        assert client._config.base_url == "https://api.qbrix.io"

    @pytest.mark.asyncio
    async def test_async_context_manager(self) -> None:
        async with AsyncQbrix(api_key="optiq_test") as client:
            assert isinstance(client, AsyncQbrix)
