from dataclasses import dataclass

from app.core.config import Settings

KNOWN_LOCAL_OLLAMA_PREFIXES = (
    "qwen",
    "llama",
    "gemma",
    "mistral",
    "phi",
    "deepseek",
    "codellama",
    "tinyllama",
)


class ProviderConfigError(ValueError):
    """Raised when a requested model cannot be resolved or its provider key is missing."""


@dataclass(frozen=True)
class ResolvedModel:
    provider: str
    upstream_model: str
    canonical_model: str
    base_url: str
    api_key: str
    supports_stream_options: bool = True


def _strip_trailing_slash(url: str) -> str:
    return url.rstrip("/")


def resolve_model(model_name: str, settings: Settings) -> ResolvedModel:
    """Resolve a requested model name into an OpenAI-compatible upstream target."""
    raw = model_name.strip()
    if not raw:
        raise ProviderConfigError("Model name must not be empty.")

    lower = raw.lower()

    if lower.startswith("ollama/"):
        upstream = raw.split("/", 1)[1].strip()
        return ResolvedModel(
            provider="ollama",
            upstream_model=upstream,
            canonical_model=f"ollama/{upstream}",
            base_url=f"{_strip_trailing_slash(settings.ollama_base_url)}/v1",
            api_key="ollama",
            supports_stream_options=True,
        )

    if lower.startswith("gemini/") or lower.startswith("gemini-"):
        upstream = raw.split("/", 1)[1].strip() if lower.startswith("gemini/") else raw
        if not settings.gemini_api_key:
            raise ProviderConfigError(
                "GEMINI_API_KEY is not configured. Add it to your local .env file."
            )
        return ResolvedModel(
            provider="gemini",
            upstream_model=upstream,
            canonical_model=upstream,
            base_url=_strip_trailing_slash(settings.gemini_base_url),
            api_key=settings.gemini_api_key,
            supports_stream_options=True,
        )

    if lower.startswith("openai/") or lower.startswith(("gpt-", "o1", "o3", "o4")):
        upstream = raw.split("/", 1)[1].strip() if lower.startswith("openai/") else raw
        if not settings.openai_api_key:
            raise ProviderConfigError(
                "OPENAI_API_KEY is not configured. Add it to your local .env file."
            )
        return ResolvedModel(
            provider="openai",
            upstream_model=upstream,
            canonical_model=upstream,
            base_url=_strip_trailing_slash(settings.openai_base_url),
            api_key=settings.openai_api_key,
            supports_stream_options=True,
        )

    if lower.startswith("anthropic/") or lower.startswith("claude-"):
        upstream = raw.split("/", 1)[1].strip() if lower.startswith("anthropic/") else raw
        if not settings.anthropic_api_key:
            raise ProviderConfigError(
                "ANTHROPIC_API_KEY is not configured. Add it to your local .env file."
            )
        return ResolvedModel(
            provider="anthropic",
            upstream_model=upstream,
            canonical_model=upstream,
            base_url=_strip_trailing_slash(settings.anthropic_base_url),
            api_key=settings.anthropic_api_key,
            supports_stream_options=False,
        )

    # Convenience mapping for bare local Ollama model names (e.g., "qwen2.5:1.5b")
    if ":" in lower or lower.startswith(KNOWN_LOCAL_OLLAMA_PREFIXES):
        return ResolvedModel(
            provider="ollama",
            upstream_model=raw,
            canonical_model=f"ollama/{raw}",
            base_url=f"{_strip_trailing_slash(settings.ollama_base_url)}/v1",
            api_key="ollama",
            supports_stream_options=True,
        )

    raise ProviderConfigError(
        f"Unsupported model '{raw}'. Use prefixes like 'gemini-...', 'ollama/qwen2.5:1.5b', "
        "or 'openai/...'."
    )


def list_configured_models(settings: Settings) -> list[dict[str, str]]:
    models: list[dict[str, str]] = [
        {"id": "ollama/qwen2.5:1.5b", "object": "model", "owned_by": "ollama"},
    ]
    if settings.gemini_api_key:
        models.extend(
            [
                {"id": "gemini-3.5-flash-lite", "object": "model", "owned_by": "gemini"},
                {"id": "gemini-3.5-flash", "object": "model", "owned_by": "gemini"},
                {"id": "gemini-flash-lite-latest", "object": "model", "owned_by": "gemini"},
            ]
        )
    if settings.openai_api_key:
        models.append({"id": "gpt-4o-mini", "object": "model", "owned_by": "openai"})
    return models
