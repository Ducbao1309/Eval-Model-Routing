import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.providers.registry import ResolvedModel


class UpstreamHTTPError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class StreamParseState:
    output_parts: list[str] = field(default_factory=list)
    tool_call_parts: list[str] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    saw_first_token: bool = False
    saw_done: bool = False

    @property
    def combined_output(self) -> str:
        if self.output_parts:
            return "".join(self.output_parts)
        return "".join(self.tool_call_parts)


def parse_sse_data_line(line: str, state: StreamParseState) -> bool:
    """Parse one SSE line and update state. Returns True if this line delivered the first token."""
    stripped = line.strip()
    if not stripped.startswith("data:"):
        return False

    data_str = stripped[5:].strip()
    if not data_str:
        return False
    if data_str == "[DONE]":
        state.saw_done = True
        return False

    try:
        payload = json.loads(data_str)
    except json.JSONDecodeError:
        return False

    got_first_token = False
    choices = payload.get("choices") or []
    if choices:
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        if content:
            state.output_parts.append(content)
            if not state.saw_first_token:
                state.saw_first_token = True
                got_first_token = True
        tool_calls = delta.get("tool_calls")
        if tool_calls:
            state.tool_call_parts.append(json.dumps(tool_calls, ensure_ascii=False))
            if not state.saw_first_token:
                state.saw_first_token = True
                got_first_token = True

    usage = payload.get("usage")
    if isinstance(usage, dict):
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        if isinstance(prompt_tokens, int):
            state.input_tokens = prompt_tokens
        if isinstance(completion_tokens, int):
            state.output_tokens = completion_tokens

    return got_first_token


def build_upstream_headers(resolved: ResolvedModel) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {resolved.api_key}",
        "Content-Type": "application/json",
    }


def extract_non_stream_output(payload: dict[str, Any]) -> tuple[str | None, int | None, int | None]:
    output_text: str | None = None
    choices = payload.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            output_text = content
        elif content is not None:
            output_text = json.dumps(content, ensure_ascii=False)
        elif message.get("tool_calls"):
            output_text = json.dumps(message["tool_calls"], ensure_ascii=False)

    usage = payload.get("usage") or {}
    in_tok = usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None
    out_tok = (
        usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
    )
    return output_text, in_tok, out_tok


def _sanitize_error_body(raw_body: bytes) -> str:
    text = raw_body.decode("utf-8", errors="replace").strip()
    return text[:500] if text else "Upstream provider returned an error."


async def send_non_streaming(
    http_client: httpx.AsyncClient,
    resolved: ResolvedModel,
    payload: dict[str, Any],
) -> tuple[int, dict[str, Any]]:
    url = f"{resolved.base_url}/chat/completions"
    body = {**payload, "model": resolved.upstream_model, "stream": False}
    response = await http_client.post(url, headers=build_upstream_headers(resolved), json=body)
    if response.status_code >= 400:
        raise UpstreamHTTPError(response.status_code, _sanitize_error_body(response.content))
    return response.status_code, response.json()
