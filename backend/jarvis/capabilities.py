"""Per-provider/model capability records with provenance, per docs/architecture/provider-contract.md.

`supported=False` means the adapter genuinely cannot do it (verified against the adapter code);
`None` means unknown/untested. A user override is recorded as reported, never as verified.
"""

from __future__ import annotations

from collections.abc import Mapping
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
) -> dict[str, Capability]:
    """Merge adapter-static limits with user overrides (the only supported override source)."""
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
        else:
            result[name] = Capability(
                supported=adapter_limit,
                evidence=CapabilityEvidence(
                    source="adapter_static", adapter_version=adapter_version, confidence="verified"
                ),
            )
    return result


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
