"""Provider registry: name -> adapter, built from settings."""

from __future__ import annotations

from collections.abc import Iterable

from ..config import Settings
from .base import Provider, ProviderError
from .openai_compat import OpenAICompatibleProvider


class UnknownProvider(LookupError):
    pass


class ProviderRegistry:
    def __init__(self, providers: Iterable[Provider]) -> None:
        self._providers = list(providers)
        names = [p.name for p in self._providers]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate provider names in registry: {names}")

    def __len__(self) -> int:
        return len(self._providers)

    def all(self) -> list[Provider]:
        return list(self._providers)

    def get(self, name: str) -> Provider:
        for provider in self._providers:
            if provider.name == name:
                return provider
        raise UnknownProvider(f"unknown provider: {name}")

    def default(self) -> Provider | None:
        return self._providers[0] if self._providers else None


def build_registry(settings: Settings) -> ProviderRegistry:
    """Every configured provider currently speaks the OpenAI-compatible shape."""
    providers: list[Provider] = [
        OpenAICompatibleProvider(
            name=cfg.name,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            models=cfg.models,
            timeout=settings.request_timeout,
            capability_overrides=cfg.capabilities,
            display_name=cfg.display_name,
        )
        for cfg in settings.providers
    ]
    return ProviderRegistry(providers)


__all__ = [
    "OpenAICompatibleProvider",
    "ProviderError",
    "ProviderRegistry",
    "UnknownProvider",
    "build_registry",
]
