"""Per-provider/model capability records with provenance, per docs/architecture/provider-contract.md.

`supported=False` means the adapter genuinely cannot do it (verified against the adapter code);
`None` means unknown/untested. A user override is recorded as reported, never as verified.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CAPABILITY_NAMES = (
    "streaming",
    "vision",
    "embeddings",
    "tool_calling",
    "structured_output",
    "audio_input",
    "audio_output",
)

# What the OpenAI-compatible adapter in this repository actually implements.
ADAPTER_LIMITS: dict[str, bool | None] = {name: False for name in CAPABILITY_NAMES}


class CapabilityEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: Literal["provider_metadata", "adapter_static", "probe", "user_override"]
    observed_at: datetime | None = None
    adapter_version: str
    confidence: Literal["verified", "reported", "unknown"]


class Capability(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    supported: bool | None
    constraints: dict[str, Any] = Field(default_factory=dict)
    evidence: CapabilityEvidence


def capabilities_for(
    overrides: Mapping[str, bool | None] | None,
    adapter_version: str,
    implemented: Collection[str] = (),
    unverified: Collection[str] = (),
) -> dict[str, Capability]:
    """Merge adapter-static limits with user overrides (the only supported override source).

    `implemented` names capabilities the adapter code implements but has not probed: they are
    `adapter_static`/`reported` — supported because the code path exists, not yet `verified`
    against a real vendor (ADR-008 evidence honesty). `unverified` says the same about adapter
    limits that stay `False`: the code cannot do it, but no vendor check was made either.
    User overrides win over both and are always `user_override`/`reported`.
    """
    overrides = overrides or {}
    result: dict[str, Capability] = {}
    for name, adapter_limit in ADAPTER_LIMITS.items():
        if name in overrides:
            result[name] = Capability(
                supported=overrides[name],
                evidence=CapabilityEvidence(
                    source="user_override", adapter_version=adapter_version, confidence="reported"
                ),
            )
        elif name in implemented:
            result[name] = Capability(
                supported=True,
                evidence=CapabilityEvidence(
                    source="adapter_static", adapter_version=adapter_version, confidence="reported"
                ),
            )
        else:
            confidence: Literal["verified", "reported"] = (
                "reported" if name in unverified else "verified"
            )
            result[name] = Capability(
                supported=adapter_limit,
                evidence=CapabilityEvidence(
                    source="adapter_static",
                    adapter_version=adapter_version,
                    confidence=confidence,
                ),
            )
    return result


def test_only_capabilities(
    overrides: Mapping[str, bool | None] | None,
    adapter_version: str,
    implemented: Collection[str] = (),
) -> dict[str, Capability]:
    """Test hook: no model is trustworthy yet, so a declared support is only a claim (ADR-008).

    `implemented` names capabilities the fake adapter actually implements (code path exists):
    `adapter_static`/`reported`, never `verified` against a real vendor.
    """
    records = capabilities_for(overrides, adapter_version, implemented=implemented)
    return {
        name: record.model_copy(
            update={"evidence": record.evidence.model_copy(update={"confidence": "reported"})}
        )
        if record.supported is True
        else record
        for name, record in records.items()
    }


def validate_overrides(
    overrides: Mapping[str, Any], models: tuple[str, ...] | list[str]
) -> dict[str, dict[str, bool | None]]:
    """Reject typos at the config boundary instead of silently ignoring them."""
    if not overrides:
        return {}
    if not models:
        raise ValueError("capabilities cannot be declared without models")
    cleaned: dict[str, dict[str, bool | None]] = {}
    for model_id, per_capability in overrides.items():
        if model_id not in models:
            raise ValueError(f"capabilities reference unknown model: {model_id!r}")
        for name, value in per_capability.items():
            if name not in CAPABILITY_NAMES:
                raise ValueError(f"unknown capability {name!r} for model {model_id!r}")
            if value is not None and not isinstance(value, bool):
                raise ValueError(f"capability {name!r} for model {model_id!r} must be true, false or null")
        cleaned[model_id] = dict(per_capability)
    return cleaned
