from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # General
    app_env: str = "development"
    app_name: str = "ParetoLLM"
    log_level: str = "INFO"

    # Database & Redis
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/eval_routing"
    database_url_sync: str = "postgresql://postgres:postgres@localhost:5432/eval_routing"
    redis_url: str = "redis://localhost:6379/0"

    # Security
    master_encryption_key: str = ""
    jwt_secret: str = ""
    virtual_api_key_prefix: str = "pllm_live_"

    # Embeddings (fixed 768-dim; always filter by embedding_model in pgvector queries)
    embedding_provider: str = "ollama"
    embedding_model: str = "nomic-embed-text"
    embedding_dim: int = 768

    # Upstream Providers
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com/v1"

    # Eval, Pricing & Proxy
    default_judge_model: str = "gemini-3.5-flash-lite"
    pricing_config_path: str = "./apps/api/app/core/pricing.yaml"
    proxy_connect_timeout_seconds: float = 10.0
    proxy_read_timeout_seconds: float = 120.0
    telemetry_enqueue_timeout_seconds: float = 0.5
    cors_origins: str = "http://localhost:3000"

    # Semantic cache defaults (used starting Week 6)
    semantic_cache_max_temperature: float = 0.2
    semantic_cache_default_threshold: float = 0.94
    semantic_cache_default_ttl_seconds: int = 86400

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
