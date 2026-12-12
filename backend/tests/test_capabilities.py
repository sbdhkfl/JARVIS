from __future__ import annotations

import pytest
from jarvis.capabilities import (
    ADAPTER_LIMITS,
    CAPABILITY_NAMES,
    capabilities_for,
    validate_overrides,
)


def test_defaults_are_adapter_static_and_verified() -> None:
    records = capabilities_for(None, "1.0.0")

    assert set(records) == set(CAPABILITY_NAMES)
    for name, record in records.items():
        assert record.supported is ADAPTER_LIMITS[name]
        assert record.evidence.source == "adapter_static"
        assert record.evidence.confidence == "verified"
        assert record.evidence.adapter_version == "1.0.0"
        assert record.evidence.observed_at is None


def test_user_override_is_reported_not_verified() -> None:
    records = capabilities_for({"streaming": True}, "1.0.0")

    assert records["streaming"].supported is True
    assert records["streaming"].evidence.source == "user_override"
    assert records["streaming"].evidence.confidence == "reported"


def test_unknown_capability_stays_null_override() -> None:
    records = capabilities_for({"vision": None}, "1.0.0")
    assert records["vision"].supported is None


def test_validate_overrides_rejects_unknown_model() -> None:
    with pytest.raises(ValueError, match="unknown model"):
        validate_overrides({"ghost": {"streaming": True}}, ("real",))


def test_validate_overrides_rejects_unknown_capability() -> None:
    with pytest.raises(ValueError, match="unknown capability"):
        validate_overrides({"m": {"telepathy": True}}, ("m",))


def test_validate_overrides_rejects_non_boolean() -> None:
    with pytest.raises(ValueError, match="must be true, false or null"):
        validate_overrides({"m": {"streaming": "yes"}}, ("m",))


def test_validate_overrides_requires_models() -> None:
    with pytest.raises(ValueError, match="without models"):
        validate_overrides({"m": {"streaming": True}}, ())


def test_validate_overrides_accepts_valid_payload() -> None:
    assert validate_overrides({"m": {"streaming": True, "vision": None}}, ("m",)) == {
        "m": {"streaming": True, "vision": None}
    }
