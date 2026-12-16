from __future__ import annotations

import pytest
from pydantic import ValidationError

from qbrix.model.common import Context
from qbrix.model.decision import Decision
from qbrix.model.decision import Settings


@pytest.mark.unit
class TestContext:
    def test_minimal(self) -> None:
        ctx = Context(unit="user-1")
        assert ctx.unit == "user-1"
        assert ctx.model_dump(exclude_none=True) == {"unit": "user-1"}

    def test_properties_preserve_value_types(self) -> None:
        ctx = Context(unit="u-5", properties={"price": 20, "returning": True})
        assert ctx.properties == {"price": 20, "returning": True}
        assert isinstance(ctx.properties["price"], int)

    @pytest.mark.parametrize("unit", ["", "  ", "u" * 257])
    def test_invalid_unit_rejected(self, unit: str) -> None:
        with pytest.raises(ValidationError):
            Context(unit=unit)

    def test_unit_required(self) -> None:
        with pytest.raises(ValidationError):
            Context.model_validate({"properties": {"device": "mobile"}})


@pytest.mark.unit
class TestDecisionModels:
    def test_decision_from_dict(self) -> None:
        decision = Decision.model_validate(
            {
                "option": {"key": "bold", "name": "Bold", "config": {"n": 3}},
                "request_id": None,
                "reason": "draft",
            }
        )
        assert decision.option is not None
        assert decision.option.config == {"n": 3}
        assert decision.request_id is None

    def test_settings_offline_needs_only_a_key(self) -> None:
        settings = Settings.model_validate({"offline": {"key": "control"}})
        assert settings.offline is not None
        assert settings.offline.config == {}
        assert settings.offline.name is None
