from __future__ import annotations

import pytest
from jarvis.config import ProviderConfig, Settings
from jarvis.providers.openai_compat import OpenAICompatibleProvider
from jarvis.providers.registry import ProviderRegistry, UnknownProvider, build_registry
from jarvis.routing import CapabilityError, ModelRouter, RouterError

from .conftest import FakeProvider


def make_router(*providers: FakeProvider, default_model: str | None = None) -> ModelRouter:
    settings = Settings(default_model=default_model)
    return ModelRouter(ProviderRegistry(providers), settings)


def test_provider_prefixed_model_wins() -> None:
    a = FakeProvider("a", ("m1",))
    b = FakeProvider("b", ("m1",))
    provider, model = make_router(a, b).resolve("b/m1")
    assert provider is b
    assert model == "m1"


def test_bare_model_matches_advertising_provider() -> None:
    a = FakeProvider("a", ("m1",))
    b = FakeProvider("b", ("m2",))
    provider, model = make_router(a, b).resolve("m2")
    assert provider is b
    assert model == "m2"


def test_bare_model_shared_by_two_providers_is_ambiguous() -> None:
    a = FakeProvider("a", ("shared",))
    b = FakeProvider("b", ("shared",))
    with pytest.raises(RouterError, match="advertised by several providers"):
        make_router(a, b).resolve("shared")


def test_guessed_resolution_still_rejects_ambiguity_without_a_capability() -> None:
    # ADR-003 exception is narrow: a bare name with no requirement is never guessed.
    a = FakeProvider("a", ("shared",))
    b = FakeProvider("b", ("shared",))
    with pytest.raises(RouterError, match="advertised by several providers"):
        make_router(a, b).resolve("shared", allow_guess=True)


def test_guessed_resolution_filters_ambiguous_name_by_capability() -> None:
    # The only capability an adapter can currently prove is `streaming` (implemented, T-101),
    # so the losing provider proves its absence with an explicit user override.
    a = FakeProvider("a", ("shared",), capability_overrides={"shared": {"streaming": False}})
    b = FakeProvider("b", ("shared",))
    provider, model = make_router(a, b).resolve("shared", ["streaming"], allow_guess=True)
    assert provider is b
    assert model == "shared"


def test_guessed_resolution_never_picks_an_incapable_provider() -> None:
    # Ambiguity that no provider can resolve by capability stays an error, never a pick.
    a = FakeProvider("a", ("other",), capability_overrides={"other": {"streaming": False}})
    b = FakeProvider("b", ("other",), capability_overrides={"other": {"streaming": False}})
    with pytest.raises(RouterError, match="advertised by several providers"):
        make_router(a, b).resolve("other", ["streaming"], allow_guess=True)
    with pytest.raises(CapabilityError, match="not supported"):
        make_router(a).resolve("a/other", ["streaming"], allow_guess=True)


def test_guessed_resolution_keeps_qualified_names_capability_checked() -> None:
    a = FakeProvider("a", ("shared",), capability_overrides={"shared": {"streaming": False}})
    with pytest.raises(CapabilityError, match="not supported"):
        make_router(a).resolve("a/shared", ["streaming"], allow_guess=True)
    provider, model = make_router(a).resolve("a/shared", allow_guess=True)
    assert provider is a
    assert model == "shared"


def test_streaming_is_advertised_as_implemented_not_verified() -> None:
    # Evidence honesty (ADR-008): implemented by our adapter, never claimed as vendor-verified.
    provider = FakeProvider("a", ("m1",)).capabilities("m1")["streaming"]
    assert provider.supported is True
    assert provider.evidence.source == "adapter_static"
    assert provider.evidence.confidence == "reported"


def test_ambiguous_bare_model_is_resolved_by_qualified_name() -> None:
    a = FakeProvider("a", ("shared",))
    b = FakeProvider("b", ("shared",))
    provider, model = make_router(a, b).resolve("b/shared")
    assert provider is b
    assert model == "shared"


def test_unknown_bare_model_with_two_providers_is_an_error() -> None:
    a = FakeProvider("a", ("m1",))
    b = FakeProvider("b", ("m2",))
    with pytest.raises(RouterError, match="not served by any configured provider"):
        make_router(a, b).resolve("gpt-5")


def test_unadvertised_model_allowed_with_single_provider() -> None:
    solo = FakeProvider("solo", ())
    provider, model = make_router(solo).resolve("anything")
    assert provider is solo
    assert model == "anything"


def test_unknown_provider_prefix_is_an_error() -> None:
    with pytest.raises(RouterError, match="unknown provider"):
        make_router(FakeProvider("a", ("m1",))).resolve("nope/m1")


def test_invalid_model_reference() -> None:
    with pytest.raises(RouterError, match="invalid model reference"):
        make_router(FakeProvider("a", ("m1",))).resolve("a/")


def test_default_model_is_used_when_none_requested() -> None:
    a = FakeProvider("a", ("m1",))
    b = FakeProvider("b", ("m2",))
    provider, model = make_router(a, b, default_model="b/m2").resolve(None)
    assert provider is b
    assert model == "m2"


def test_no_model_and_no_default_is_an_error() -> None:
    with pytest.raises(RouterError, match="no model specified"):
        make_router(FakeProvider("a", ("m1",))).resolve(None)


def test_no_providers_is_an_error() -> None:
    with pytest.raises(RouterError, match="no model providers are configured"):
        make_router().resolve("m1")


def test_registry_rejects_duplicate_names() -> None:
    with pytest.raises(ValueError, match="duplicate provider names"):
        ProviderRegistry([FakeProvider("dup"), FakeProvider("dup")])


def test_registry_get_unknown() -> None:
    with pytest.raises(UnknownProvider):
        ProviderRegistry([]).get("ghost")

def test_build_registry_from_settings_creates_openai_compatible_provider() -> None:
    settings = Settings(
        providers=(
            ProviderConfig(name="p", base_url="http://x/v1", api_key="k", models=("m",)),
        ),
        request_timeout=7,
    )
    provider = build_registry(settings).get("p")
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.models() == ["m"]

def test_required_capability_passes_when_supported() -> None:
    provider = FakeProvider("a", ("m1",))
    resolved, model = make_router(provider).resolve("m1", ["streaming"])
    assert resolved is provider
    assert model == "m1"


def test_required_capability_false_is_rejected() -> None:
    provider = FakeProvider("a", ("m1",), capability_overrides={"m1": {"streaming": False}})
    with pytest.raises(CapabilityError, match="not supported") as caught:
        make_router(provider).resolve("m1", ["streaming"])
    assert caught.value.code == "capability_unsupported"


def test_required_capability_unknown_name_is_rejected() -> None:
    with pytest.raises(CapabilityError) as caught:
        make_router(FakeProvider("a", ("m1",))).resolve("m1", ["telepathy"])
    assert caught.value.code == "capability_unknown"


def test_required_capability_null_is_not_treated_as_supported() -> None:
    provider = FakeProvider("a", ("m1",), capability_overrides={"m1": {"vision": None}})
    with pytest.raises(CapabilityError, match="not verifiable"):
        make_router(provider).resolve("m1", ["vision"])
