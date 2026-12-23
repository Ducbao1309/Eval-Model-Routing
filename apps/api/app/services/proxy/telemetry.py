import asyncio
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.redis import get_arq_pool
from app.models import ApiKey, Trace

logger = logging.getLogger(__name__)

# Keep references to in-flight fallback background tasks so they are not garbage-collected.
_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()


def serialize_trace_payload(
    *,
    trace_id: uuid.UUID,
    project_id: uuid.UUID,
    api_key_id: uuid.UUID | None,
    prompt_hash: str,
    system_prompt_hash: str | None,
    tools_hash: str | None,
    temperature: float | None,
    redacted_messages: list[dict[str, Any]],
    output: str | None,
    model_requested: str,
    model_used: str,
    route_reason: str,
    cache_hit: bool,
    input_tokens: int,
    output_tokens: int,
    cost_usd: Decimal,
    ttft_ms: float | None,
    total_latency_ms: float,
    proxy_overhead_ms: float | None,
    status: str,
    error_code: str | None,
    policy_version: str | None = None,
) -> dict[str, Any]:
    return {
        "id": str(trace_id),
        "project_id": str(project_id),
        "api_key_id": str(api_key_id) if api_key_id else None,
        "policy_version": policy_version,
        "prompt_hash": prompt_hash,
        "system_prompt_hash": system_prompt_hash,
        "tools_hash": tools_hash,
        "temperature": temperature,
        "redacted_messages": redacted_messages,
        "output": output,
        "model_requested": model_requested,
        "model_used": model_used,
        "route_reason": route_reason,
        "cache_hit": cache_hit,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": str(cost_usd),
        "ttft_ms": ttft_ms,
        "total_latency_ms": total_latency_ms,
        "proxy_overhead_ms": proxy_overhead_ms,
        "status": status,
        "error_code": error_code,
        "created_at": datetime.now(UTC).isoformat(),
    }


async def persist_trace_payload(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Idempotently persist a serialized trace payload into PostgreSQL."""
    created_at_raw = payload.get("created_at")
    created_at = (
        datetime.fromisoformat(created_at_raw) if created_at_raw else datetime.now(UTC)
    )
    api_key_id = uuid.UUID(payload["api_key_id"]) if payload.get("api_key_id") else None

    stmt = (
        pg_insert(Trace)
        .values(
            id=uuid.UUID(payload["id"]),
            project_id=uuid.UUID(payload["project_id"]),
            api_key_id=api_key_id,
            policy_version=payload.get("policy_version"),
            prompt_hash=payload["prompt_hash"],
            system_prompt_hash=payload.get("system_prompt_hash"),
            tools_hash=payload.get("tools_hash"),
            temperature=payload.get("temperature"),
            redacted_messages=payload["redacted_messages"],
            output=payload.get("output"),
            model_requested=payload["model_requested"],
            model_used=payload["model_used"],
            route_reason=payload.get("route_reason", "direct"),
            cache_hit=bool(payload.get("cache_hit", False)),
            input_tokens=int(payload.get("input_tokens", 0)),
            output_tokens=int(payload.get("output_tokens", 0)),
            cost_usd=Decimal(str(payload.get("cost_usd", "0"))),
            ttft_ms=payload.get("ttft_ms"),
            total_latency_ms=float(payload["total_latency_ms"]),
            proxy_overhead_ms=payload.get("proxy_overhead_ms"),
            status=payload["status"],
            error_code=payload.get("error_code"),
            created_at=created_at,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await session.execute(stmt)

    if api_key_id is not None:
        await session.execute(
            update(ApiKey).where(ApiKey.id == api_key_id).values(last_used_at=created_at)
        )
    await session.commit()


async def _persist_trace_fallback(payload: dict[str, Any]) -> None:
    try:
        session_factory = get_session_factory()
        async with session_factory() as session:
            await persist_trace_payload(session, payload)
    except Exception:
        logger.exception("Fallback trace write failed for trace_id=%s", payload.get("id"))


async def enqueue_trace(payload: dict[str, Any]) -> None:
    """Enqueue trace ingestion on Redis/ARQ without blocking client response."""
    settings = get_settings()
    try:
        pool = await asyncio.wait_for(
            get_arq_pool(),
            timeout=settings.telemetry_enqueue_timeout_seconds,
        )
        await asyncio.wait_for(
            pool.enqueue_job("ingest_trace", payload),
            timeout=settings.telemetry_enqueue_timeout_seconds,
        )
    except Exception as exc:
        logger.warning(
            "Redis trace enqueue failed (%s); falling back to async DB write for trace_id=%s",
            type(exc).__name__,
            payload.get("id"),
        )
        await _persist_trace_fallback(payload)


def schedule_trace_enqueue(payload: dict[str, Any]) -> None:
    """Enqueue trace in a shielded background task so stream cancellation never drops traces."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("No running event loop to enqueue trace_id=%s", payload.get("id"))
        return
    task = loop.create_task(enqueue_trace(payload))
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
