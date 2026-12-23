import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
from fastapi import HTTPException, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_api_key
from app.models import ApiKey
from app.providers.client import (
    StreamParseState,
    UpstreamHTTPError,
    build_upstream_headers,
    extract_non_stream_output,
    parse_sse_data_line,
    send_non_streaming,
)
from app.providers.registry import ProviderConfigError, resolve_model
from app.services.proxy.cost import compute_usage_and_cost
from app.services.proxy.hashing import (
    canonical_sha256,
    extract_system_prompt_hash,
    extract_tools_hash,
)
from app.services.proxy.telemetry import schedule_trace_enqueue, serialize_trace_payload

logger = logging.getLogger(__name__)


async def authenticate_virtual_key(authorization: str | None, db: AsyncSession) -> ApiKey:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer virtual API key.",
        )
    raw_key = authorization.split(" ", 1)[1].strip()
    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty virtual API key.",
        )
    key_hash = hash_api_key(raw_key)
    result = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True))
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked virtual API key.",
        )
    return api_key


def _redact_messages_passthrough(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Week 2 replaces this hook with the full PII redaction pipeline
    # (email, VN/intl phone, JWT/API keys, card/CCCD) before DB write & judge calls.
    return messages


def _response_headers(trace_id: uuid.UUID, model_used: str, route_reason: str) -> dict[str, str]:
    return {
        "X-Trace-Id": str(trace_id),
        "X-Model-Used": model_used,
        "X-Cache-Hit": "false",
        "X-Route-Reason": route_reason,
    }


async def handle_chat_completions(
    *,
    payload: dict[str, Any],
    api_key: ApiKey,
    http_client: httpx.AsyncClient,
    t_start: float | None = None,
) -> JSONResponse | StreamingResponse:
    settings = get_settings()
    request_start = t_start if t_start is not None else time.perf_counter()
    trace_id = uuid.uuid4()

    model_requested = str(payload.get("model", ""))
    messages = payload.get("messages") or []
    tools = payload.get("tools")
    temperature = payload.get("temperature")
    is_stream = bool(payload.get("stream", False))

    redacted_messages = _redact_messages_passthrough(messages)
    prompt_hash = canonical_sha256(redacted_messages)
    system_prompt_hash = extract_system_prompt_hash(redacted_messages)
    tools_hash = extract_tools_hash(tools)

    try:
        resolved = resolve_model(model_requested, settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    route_reason = "direct"
    headers = _response_headers(trace_id, resolved.canonical_model, route_reason)

    if not is_stream:
        t_pre_upstream = time.perf_counter()
        proxy_overhead_ms = round((t_pre_upstream - request_start) * 1000.0, 2)
        trace_status = "ok"
        error_code: str | None = None
        output_text: str | None = None
        in_tok: int | None = None
        out_tok: int | None = None

        try:
            _, data = await send_non_streaming(http_client, resolved, payload)
            t_end = time.perf_counter()
            output_text, in_tok, out_tok = extract_non_stream_output(data)
            ttft_ms = round((t_end - request_start) * 1000.0, 2)
            total_latency_ms = ttft_ms
            return JSONResponse(content=data, headers=headers)
        except UpstreamHTTPError as exc:
            t_end = time.perf_counter()
            trace_status = "error"
            error_code = f"http_{exc.status_code}"
            ttft_ms = None
            total_latency_ms = round((t_end - request_start) * 1000.0, 2)
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        except httpx.TimeoutException as exc:
            t_end = time.perf_counter()
            trace_status = "timeout"
            error_code = "upstream_timeout"
            ttft_ms = None
            total_latency_ms = round((t_end - request_start) * 1000.0, 2)
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Upstream provider timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            t_end = time.perf_counter()
            trace_status = "error"
            error_code = "upstream_connect_error"
            ttft_ms = None
            total_latency_ms = round((t_end - request_start) * 1000.0, 2)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to reach provider '{resolved.provider}'.",
            ) from exc
        finally:
            if trace_status == "ok" or in_tok is not None or out_tok is not None:
                final_in, final_out, cost_usd, _ = compute_usage_and_cost(
                    model=resolved.canonical_model,
                    provider=resolved.provider,
                    messages=redacted_messages,
                    output_text=output_text,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                )
            else:
                final_in, final_out, cost_usd = 0, 0, Decimal("0")
            trace_payload = serialize_trace_payload(
                trace_id=trace_id,
                project_id=api_key.project_id,
                api_key_id=api_key.id,
                prompt_hash=prompt_hash,
                system_prompt_hash=system_prompt_hash,
                tools_hash=tools_hash,
                temperature=temperature,
                redacted_messages=redacted_messages,
                output=output_text,
                model_requested=model_requested,
                model_used=resolved.canonical_model,
                route_reason=route_reason,
                cache_hit=False,
                input_tokens=final_in,
                output_tokens=final_out,
                cost_usd=cost_usd,
                ttft_ms=ttft_ms,
                total_latency_ms=total_latency_ms,
                proxy_overhead_ms=proxy_overhead_ms,
                status=trace_status,
                error_code=error_code,
            )
            schedule_trace_enqueue(trace_payload)

    # --- Streaming SSE path ---
    upstream_url = f"{resolved.base_url}/chat/completions"
    stream_body: dict[str, Any] = {**payload, "model": resolved.upstream_model, "stream": True}
    if resolved.supports_stream_options and "stream_options" not in stream_body:
        stream_body["stream_options"] = {"include_usage": True}

    t_pre_upstream = time.perf_counter()
    proxy_overhead_ms = round((t_pre_upstream - request_start) * 1000.0, 2)

    async def event_stream() -> AsyncIterator[bytes]:
        state = StreamParseState()
        ttft_ms: float | None = None
        trace_status = "ok"
        error_code: str | None = None
        body_to_send = stream_body

        try:
            for attempt in range(2):
                async with http_client.stream(
                    "POST",
                    upstream_url,
                    headers=build_upstream_headers(resolved),
                    json=body_to_send,
                ) as resp:
                    if resp.status_code >= 400:
                        err_bytes = await resp.aread()
                        err_text = err_bytes.decode("utf-8", errors="replace").strip()[:500]
                        if (
                            attempt == 0
                            and resp.status_code == 400
                            and "stream_options" in body_to_send
                            and "stream_options" in err_text.lower()
                        ):
                            body_to_send = {
                                k: v for k, v in body_to_send.items() if k != "stream_options"
                            }
                            continue
                        trace_status = "error"
                        error_code = f"http_{resp.status_code}"
                        err_event = {"error": {"message": err_text, "code": resp.status_code}}
                        yield f"data: {json.dumps(err_event)}\n\ndata: [DONE]\n\n".encode()
                        return

                    async for line in resp.aiter_lines():
                        if not line:
                            yield b"\n"
                            continue
                        if parse_sse_data_line(line, state):
                            ttft_ms = round((time.perf_counter() - request_start) * 1000.0, 2)
                        yield f"{line}\n".encode()
                    return
        except asyncio.CancelledError:
            trace_status = "cancelled"
            error_code = "client_disconnected"
            raise
        except httpx.TimeoutException:
            trace_status = "timeout"
            error_code = "upstream_timeout"
            yield (
                b'data: {"error":{"message":"Upstream provider timed out.",'
                b'"code":504}}\n\ndata: [DONE]\n\n'
            )
        except httpx.HTTPError:
            trace_status = "error"
            error_code = "upstream_connect_error"
            err_msg = f"Failed to reach provider {resolved.provider}."
            err_event = {"error": {"message": err_msg, "code": 502}}
            yield f"data: {json.dumps(err_event)}\n\ndata: [DONE]\n\n".encode()
        finally:
            total_latency_ms = round((time.perf_counter() - request_start) * 1000.0, 2)
            output_text = state.combined_output or None
            has_usage = state.input_tokens is not None or state.output_tokens is not None
            if trace_status == "ok" or has_usage:
                final_in, final_out, cost_usd, _ = compute_usage_and_cost(
                    model=resolved.canonical_model,
                    provider=resolved.provider,
                    messages=redacted_messages,
                    output_text=output_text,
                    input_tokens=state.input_tokens,
                    output_tokens=state.output_tokens,
                )
            else:
                final_in, final_out, cost_usd = 0, 0, Decimal("0")
            trace_payload = serialize_trace_payload(
                trace_id=trace_id,
                project_id=api_key.project_id,
                api_key_id=api_key.id,
                prompt_hash=prompt_hash,
                system_prompt_hash=system_prompt_hash,
                tools_hash=tools_hash,
                temperature=temperature,
                redacted_messages=redacted_messages,
                output=output_text,
                model_requested=model_requested,
                model_used=resolved.canonical_model,
                route_reason=route_reason,
                cache_hit=False,
                input_tokens=final_in,
                output_tokens=final_out,
                cost_usd=cost_usd,
                ttft_ms=ttft_ms,
                total_latency_ms=total_latency_ms,
                proxy_overhead_ms=proxy_overhead_ms,
                status=trace_status,
                error_code=error_code,
            )
            schedule_trace_enqueue(trace_payload)

    stream_headers = {
        **headers,
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=stream_headers,
    )
