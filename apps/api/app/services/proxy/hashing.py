import hashlib
import json
from typing import Any


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_system_prompt_hash(messages: list[dict[str, Any]]) -> str | None:
    system_parts = [
        {"role": m.get("role"), "content": m.get("content")}
        for m in messages
        if m.get("role") in ("system", "developer")
    ]
    if not system_parts:
        return None
    return canonical_sha256(system_parts)


def extract_tools_hash(tools: list[dict[str, Any]] | None) -> str | None:
    if not tools:
        return None
    return canonical_sha256(tools)
