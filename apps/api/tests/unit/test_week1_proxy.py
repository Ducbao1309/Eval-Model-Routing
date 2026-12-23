import base64
import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.pricing import PricingTable
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    generate_virtual_api_key,
    hash_api_key,
)
from app.providers.client import StreamParseState, parse_sse_data_line
from app.providers.registry import ProviderConfigError, resolve_model
from app.services.proxy.cost import estimate_messages_tokens, estimate_text_tokens
from app.services.proxy.hashing import (
    canonical_sha256,
    extract_system_prompt_hash,
    extract_tools_hash,
)

PRICING_PATH = Path(__file__).resolve().parents[2] / "app" / "core" / "pricing.yaml"


def test_resolve_ollama_prefixed_and_bare() -> None:
    settings = Settings(ollama_base_url="http://host.docker.internal:11434", gemini_api_key="")
    prefixed = resolve_model("ollama/qwen2.5:1.5b", settings)
    bare = resolve_model("qwen2.5:1.5b", settings)
    assert prefixed.provider == "ollama"
    assert prefixed.upstream_model == "qwen2.5:1.5b"
    assert prefixed.base_url == "http://host.docker.internal:11434/v1"
    assert bare == prefixed


def test_resolve_gemini_requires_key() -> None:
    missing = Settings(gemini_api_key="")
    with pytest.raises(ProviderConfigError, match="GEMINI_API_KEY"):
        resolve_model("gemini-3.5-flash-lite", missing)

    configured = Settings(gemini_api_key="test-key-value")
    resolved = resolve_model("gemini-3.5-flash-lite", configured)
    assert resolved.provider == "gemini"
    assert resolved.upstream_model == "gemini-3.5-flash-lite"
    assert resolved.canonical_model == "gemini-3.5-flash-lite"
    assert resolved.base_url.endswith("/v1beta/openai")


def test_pricing_decimal_calculation() -> None:
    table = PricingTable.from_yaml(PRICING_PATH)
    gemini_cost, gemini_sim = table.calculate_cost_usd(
        "gemini-3.5-flash-lite", "gemini", input_tokens=1000, output_tokens=500
    )
    assert gemini_cost == Decimal("0.00030000")
    assert gemini_sim is True

    ollama_cost, ollama_sim = table.calculate_cost_usd(
        "ollama/qwen2.5:1.5b", "ollama", input_tokens=1000, output_tokens=500
    )
    assert ollama_cost == Decimal("0.00000000")
    assert ollama_sim is False


def test_sse_stream_parser_tracks_first_token_text_and_usage() -> None:
    state = StreamParseState()
    chunk_role = {"choices": [{"delta": {"role": "assistant"}}]}
    chunk_1 = {"choices": [{"delta": {"content": "Hello "}}]}
    chunk_2 = {"choices": [{"delta": {"content": "ParetoLLM"}}]}
    chunk_usage = {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 4}}

    assert parse_sse_data_line(f"data: {json.dumps(chunk_role)}", state) is False
    assert parse_sse_data_line(f"data: {json.dumps(chunk_1)}", state) is True
    assert parse_sse_data_line(f"data: {json.dumps(chunk_2)}", state) is False
    assert parse_sse_data_line(f"data: {json.dumps(chunk_usage)}", state) is False
    assert parse_sse_data_line("data: [DONE]", state) is False

    assert state.combined_output == "Hello ParetoLLM"
    assert state.input_tokens == 12
    assert state.output_tokens == 4
    assert state.saw_done is True


def test_hashing_and_token_estimation() -> None:
    messages_a = [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "Hi"}]
    messages_b = [{"content": "Be brief", "role": "system"}, {"content": "Hi", "role": "user"}]
    assert canonical_sha256(messages_a) == canonical_sha256(messages_b)
    assert extract_system_prompt_hash(messages_a) is not None
    assert extract_tools_hash(None) is None
    assert extract_tools_hash([{"type": "function", "function": {"name": "ping"}}]) is not None
    assert estimate_text_tokens("12345678") == 2
    assert estimate_messages_tokens(messages_a) > 0


def test_virtual_key_and_fernet_roundtrip() -> None:
    raw, prefix, digest = generate_virtual_api_key("pllm_live_")
    assert raw.startswith("pllm_live_")
    assert raw.startswith(prefix)
    assert hash_api_key(raw) == digest

    master_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    token = encrypt_secret("my-provider-secret", master_key)
    assert token != "my-provider-secret"
    assert decrypt_secret(token, master_key) == "my-provider-secret"
