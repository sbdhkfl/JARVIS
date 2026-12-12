"""Model routing.

Resolution order for a requested model string:
1. ``provider/model`` -> that provider, no guessing.
2. bare ``model`` advertised by a configured provider -> that provider
   (first in config order if several advertise it).
3. bare ``model`` not advertised anywhere: only allowed when exactly one provider is
   configured (it cannot be sent to the wrong vendor); otherwise RouterError.
4. no model given -> ``JARVIS_DEFAULT_MODEL``, resolved as above.
"""

from __future__ import annotations

from .config import Settings
from .providers.base import Provider
from .providers.registry import ProviderRegistry, UnknownProvider


class RouterError(ValueError):
    """The requested model cannot be mapped to a configured provider."""


class ModelRouter:
    def __init__(self, registry: ProviderRegistry, settings: Settings) -> None:
        self._registry = registry
        self._default_model = settings.default_model

    def resolve(self, model: str | None = None) -> tuple[Provider, str]:
        if len(self._registry) == 0:
            raise RouterError("no model providers are configured")

        requested = (model or self._default_model or "").strip()
        if not requested:
            raise RouterError("no model specified and JARVIS_DEFAULT_MODEL is unset")

        if "/" in requested:
            provider_name, _, model_name = requested.partition("/")
            if not provider_name or not model_name:
                raise RouterError(f"invalid model reference: {requested!r}")
            try:
                return self._registry.get(provider_name), model_name
            except UnknownProvider:
                raise RouterError(f"unknown provider: {provider_name!r}") from None

        matches = [provider for provider in self._registry.all() if requested in provider.models()]
        if len(matches) == 1:
            return matches[0], requested
        if len(matches) > 1:
            names = ", ".join(sorted(p.name for p in matches))
            raise RouterError(
                f"model {requested!r} is advertised by several providers ({names}); "
                f"use 'provider/model' to choose one"
            )

        if len(self._registry) == 1:
            return self._registry.all()[0], requested

        known = sorted({m for p in self._registry.all() for m in p.models()})
        hint = f" known models: {', '.join(known)}" if known else ""
        raise RouterError(
            f"model {requested!r} is not served by any configured provider;{hint} use 'provider/model'"
        )
