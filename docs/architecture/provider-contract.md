# Provider and Model Capability Contract

## Goals

A provider is a replaceable integration, not an application policy layer. Normalize chat, streaming, model discovery and modality-specific operations while retaining provider/model identity and safe diagnostics. Support Ollama, llama.cpp, LM Studio, generic OpenAI-compatible endpoints, OpenAI, NVIDIA APIs, DeepSeek APIs and custom providers. A compatible HTTP endpoint may share an adapter only when its actual protocol and feature behavior match; vendor name alone does not guarantee capability.

The inspected scaffold currently implements one non-streaming OpenAI-compatible chat adapter. The target below is a contract specification, not current functionality.

## Identity and descriptors

- `provider_id`: stable local slug, unique in one installation.
- `provider_type`: adapter identifier and adapter contract version.
- `display_name`, `endpoint_kind` (`local`, `remote`, `custom`), configured status, health state, and safe non-secret configuration summary.
- Credentials are a `credential_ref` resolved only at the adapter boundary. Never return secret value or serialize it.
- Each `model_id` is provider-scoped. A display label is not a routing key.

## Capability record

Capabilities are **per provider/model**, not global vendor flags. Each independently describes `streaming`, `vision`, `embeddings`, `tool_calling`, structured output, audio input/output and supported modalities. Use `supported: true | false | null` (`null` means unknown/not tested), with optional constraints (e.g. context window, image detail, audio formats) and:

```text
CapabilityEvidence {
  source: "provider_metadata" | "adapter_static" | "probe" | "user_override"
  observed_at: UTC timestamp | null
  adapter_version: string
  confidence: "verified" | "reported" | "unknown"
}
```

A reported capability is not verified. A network probe must be opt-in if it sends user data or incurs cost. Capability metadata is advisory about protocol support; it never grants permission to access camera, screen, tools or remote services. If required capability is `false` or `null`, the operation must not silently proceed: return a clear unsupported/unknown error or ask the user to select a verified model.

## Provider port (language-neutral)

```text
ProviderAdapter
  descriptor() -> ProviderDescriptor
  list_models(refresh_policy) -> ModelDescriptor[]
  chat(request, cancellation) -> ChatResponse
  stream_chat(request, cancellation) -> Async[ChatEvent]       # when supported
  embed(request, cancellation) -> EmbeddingResponse            # when supported
  close() -> void
```

Methods absent from a provider are explicit unsupported operations, not silent no-ops. `chat` accepts normalized messages, optional generation parameters, response format, context, and only approved tool schemas. It returns content/structured output, provider/model IDs, finish reason, usage and sanitized metadata. Streaming events are typed `started`, `delta`, `tool_proposal`, `usage`, `completed`, `failed`; emit one terminal event. Provider adapters do not execute tools.

## Routing and failure behavior

- Resolve explicit `provider_id/model_id` exactly; never guess across providers.
- An unqualified model may resolve only when uniquely advertised or when the caller explicitly selected a provider.
- Apply capability requirements before a run; do not infer support from adapter family.
- Timeouts, cancellation, rate limits, auth errors, unavailable models, malformed responses and unsupported operations map to stable internal error codes. Preserve safe status/retry metadata; redact upstream bodies and headers.
- Retry only on transient, idempotent provider operations and under bounded policy. Never duplicate tool side effects.
- Local providers may use loopback or a configured endpoint; protect against SSRF and rebinding for user-entered URLs, and make network targets visible.

## Initial adapter mapping

| Requested provider | Initial integration direction | Verification requirement |
|---|---|---|
| Ollama | Prefer its native API where features differ; compatible endpoint may be an optional adapter mode | Streaming, model discovery and vision/tool support tested per version/model |
| llama.cpp | Support server-compatible endpoint and explicit native differences | Discovery/API version, multimodal server/model matrix |
| LM Studio | OpenAI-compatible mode initially when it matches contract | Streaming, tool and vision behavior verified against supported releases |
| OpenAI-compatible/custom | Configurable base URL with strict validation and explicit trust | Contract conformance and URL/credential safety |
| OpenAI, NVIDIA, DeepSeek | Dedicated adapter or compatible adapter only after endpoint/feature conformance review | Capabilities, auth, errors, rate limits, streaming and version compatibility tested |

Adapters are added incrementally from highest user value; this table does not claim any provider besides the currently implemented generic compatible adapter is supported today.
