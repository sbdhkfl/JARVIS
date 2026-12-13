"""Model routing.

Resolution order for a requested model string:
1. ``provider/model`` -> that provider, no guessing.
2. bare ``model`` advertised by exactly one configured provider -> that provider.
3. bare ``model`` advertised by several providers -> RouterError (ambiguous; no config order).
4. bare ``model`` not advertised anywhere: only allowed when exactly one provider is
   configured (it cannot be sent to the wrong vendor); otherwise RouterError.
5. no model given -> ``JARVIS_DEFAULT_MODEL``, resolved as above.
6. bare ``model`` advertised by several providers, ``allow_guess=True`` -> the providers that can
   serve every ``required`` capability (consulted only when a caller needs a capability). Never a
   provider lacking one, never config order.
7. ``required`` capabilities are checked last and fail closed (T-105).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .capabilities import Capability
from .config import Settings
from .providers.base import Provider
from .providers.registry import ProviderRegistry, UnknownProvider


class RouterError(ValueError):
    """The requested model cannot be mapped to a configured provider."""


class CapabilityError(RouterError):
    """A required capability is unsupported (or not verifiable) for the selected model."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _supports_all(capabilities: Mapping[str, Capability], required: Sequence[str]) -> bool:
    # An unknown capability name must not filter here: resolve() reports it as capability_unknown.
    return all(
        capabilities[name].supported is True for name in required if name in capabilities
    )


class ModelRouter:
    def __init__(self, registry: ProviderRegistry, settings: Settings) -> None:
        self._registry = registry
        self._default_model = settings.default_model

    def resolve(
        self, model: str | None = None, required: Sequence[str] = (), allow_guess: bool = False
    ) -> tuple[Provider, str]:
        provider, model_id = self._resolve(model, required if allow_guess else ())
        capabilities = provider.capabilities(model_id) if required else {}
        for name in required:
            record = capabilities.get(name)
            if record is None:
                raise CapabilityError("capability_unknown", f"unknown capability: {name!r}")
            if record.supported is not True:
                state = "not supported" if record.supported is False else "not verifiable"
                raise CapabilityError(
                    "capability_unsupported",
                    f"model {model_id!r} on provider {provider.name!r}: "
                    f"capability {name!r} is {state}",
                )
        return provider, model_id

    def _resolve(self, model: str | None, required: Sequence[str] = ()) -> tuple[Provider, str]:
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
            # A caller that needs a capability may narrow an ambiguous name to the capable
            # providers (ADR-003 exception); resolve() still fails closed if that is not exactly one.
            eligible = [
                p for p in matches if not required or _supports_all(p.capabilities(requested), required)
            ]
            if len(eligible) == 1:
                return eligible[0], requested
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
