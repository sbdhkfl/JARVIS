from __future__ import annotations

import pytest
from jarvis.config import ProviderConfig, Settings
from jarvis.providers.openai_compat import OpenAICompatibleProvider
from jarvis.providers.registry import ProviderRegistry, UnknownProvider, build_registry
from jarvis.routing import ModelRouter, RouterError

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
