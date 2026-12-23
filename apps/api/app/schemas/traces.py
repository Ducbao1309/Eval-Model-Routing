import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class TraceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    api_key_id: uuid.UUID | None = None
    model_requested: str
    model_used: str
    route_reason: str
    cache_hit: bool
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    ttft_ms: float | None = None
    total_latency_ms: float
    proxy_overhead_ms: float | None = None
    status: str
    error_code: str | None = None
    created_at: datetime


class TraceDetail(TraceSummary):
    policy_version: str | None = None
    prompt_hash: str
    system_prompt_hash: str | None = None
    tools_hash: str | None = None
    temperature: float | None = None
    redacted_messages: list[dict[str, Any]]
    output: str | None = None
    shadow_of_trace_id: uuid.UUID | None = None
    embedding_model: str | None = None


class TraceListResponse(BaseModel):
    items: list[TraceSummary]
    total: int
    limit: int
    offset: int
