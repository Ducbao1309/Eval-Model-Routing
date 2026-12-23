import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

EMBEDDING_DIM = 768


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    daily_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    pii_policy_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text(
            '\'{"email": true, "phone": true, "api_key": true, "card": true, "cccd": true}\'::jsonb'
        ),
    )
    provider_api_keys_encrypted: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="project")
    traces: Mapped[list["Trace"]] = relationship(back_populates="project")
    datasets: Mapped[list["Dataset"]] = relationship(back_populates="project")
    routing_policies: Mapped[list["RoutingPolicy"]] = relationship(back_populates="project")


class ApiKey(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "api_keys"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    key_prefix: Mapped[str] = mapped_column(Text, nullable=False)
    key_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, nullable=False, server_default="60")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="api_keys")


class Trace(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "traces"
    __table_args__ = (
        Index("ix_traces_project_created_at", "project_id", text("created_at DESC")),
        Index(
            "ix_traces_cache_scope",
            "project_id",
            "system_prompt_hash",
            "tools_hash",
            "policy_version",
            text("created_at DESC"),
        ),
        Index(
            "ix_traces_shadow_of",
            "shadow_of_trace_id",
            postgresql_where=text("shadow_of_trace_id IS NOT NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    policy_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_hash: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    tools_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    redacted_messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_requested: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[str] = mapped_column(Text, nullable=False)
    route_reason: Mapped[str] = mapped_column(Text, nullable=False, server_default="direct")
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 8), nullable=False, server_default="0"
    )
    ttft_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    proxy_overhead_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    shadow_of_trace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("traces.id", ondelete="SET NULL"), nullable=True
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)

    project: Mapped["Project"] = relationship(back_populates="traces")


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "datasets"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[str] = mapped_column(Text, nullable=False, server_default="v1")

    project: Mapped["Project"] = relationship(back_populates="datasets")
    items: Mapped[list["DatasetItem"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class DatasetItem(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "dataset_items"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    input_messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    assertions_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    rubric: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty_tag: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_tag: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_trace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("traces.id", ondelete="SET NULL"), nullable=True
    )

    dataset: Mapped["Dataset"] = relationship(back_populates="items")


class EvalRun(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "eval_runs"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_runs.id", ondelete="SET NULL"), nullable=True
    )
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_models: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    judge_model: Mapped[str | None] = mapped_column(Text, nullable=True)
    rubric_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    use_position_swap: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    total_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 8), nullable=False, server_default="0"
    )
    progress_done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    progress_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["EvalResult"]] = relationship(
        back_populates="eval_run", cascade="all, delete-orphan"
    )


class EvalResult(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "eval_results"
    __table_args__ = (
        UniqueConstraint(
            "eval_run_id",
            "dataset_item_id",
            "model",
            name="uq_eval_results_run_item_model",
        ),
    )

    eval_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False
    )
    dataset_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("dataset_items.id", ondelete="CASCADE"), nullable=False
    )
    model: Mapped[str] = mapped_column(Text, nullable=False)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    deterministic_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    deterministic_details_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    judge_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    judge_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    position_swap_consistent: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 8), nullable=True)
    human_label: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    eval_run: Mapped["EvalRun"] = relationship(back_populates="results")


class RoutingPolicy(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "routing_policies"
    __table_args__ = (
        Index(
            "uq_routing_policies_active_per_project",
            "project_id",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    project: Mapped["Project"] = relationship(back_populates="routing_policies")
