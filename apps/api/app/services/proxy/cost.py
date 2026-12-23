from decimal import Decimal
from typing import Any

from app.core.pricing import get_pricing_table


def estimate_text_tokens(text: str | None) -> int:
    """Lightweight heuristic token estimator used only when upstream omits usage."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    total_chars = 0
    for msg in messages:
        total_chars += len(str(msg.get("role", "")))
        content = msg.get("content")
        if isinstance(content, str):
            total_chars += len(content)
        elif content is not None:
            total_chars += len(str(content))
        total_chars += 12  # rough framing overhead per message
    return max(1, (total_chars + 3) // 4)


def compute_usage_and_cost(
    *,
    model: str,
    provider: str,
    messages: list[dict[str, Any]],
    output_text: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
) -> tuple[int, int, Decimal, bool]:
    """Return (input_tokens, output_tokens, cost_usd, is_simulated_cost)."""
    resolved_in = input_tokens if input_tokens is not None else estimate_messages_tokens(messages)
    resolved_out = output_tokens if output_tokens is not None else estimate_text_tokens(output_text)
    cost_usd, is_simulated = get_pricing_table().calculate_cost_usd(
        model=model,
        provider=provider,
        input_tokens=resolved_in,
        output_tokens=resolved_out,
    )
    return resolved_in, resolved_out, cost_usd, is_simulated
