# Architecture & Technical Design — ParetoLLM

## 1. High-Level System Architecture

```mermaid
flowchart TD
    Client["App / Agent / CI"] -->|"OpenAI-compatible HTTP/SSE"| Proxy
    Web["Next.js App Router (apps/web)<br/>UI + Auth + SSE"] -->|"REST + SSE Live Progress"| EvalAPI

    subgraph API["Python FastAPI Backend (apps/api)"]
        Proxy["Proxy Gateway<br/>/v1/chat/completions<br/>PII Redact + Rate Limit + Budget Cap"]
        Router["Policy & Router<br/>Semantic Cache + Fallback + Shadow"]
        EvalAPI["Eval & Dataset REST API<br/>+ GitHub Action Gate"]
        Proxy --> Router
    end

    Proxy -->|"enqueue trace / rate limit"| Redis["Redis 7<br/>(Queue, Rate Limit, Hot Path)"]
    Router -->|"cache / embed / policy"| PG["PostgreSQL 16 + pgvector<br/>(Traces, Datasets, Evals, Embeddings, Policies)"]
    EvalAPI -->|"enqueue eval job"| Worker["ARQ Async Workers (apps/worker)<br/>(Replay, LLM Judge, Shadow Mode, Batch Embed)"]
    Worker --> PG
    Worker --> Redis
```

## 2. Monorepo Module Boundaries

### `apps/api` — FastAPI Backend
- `app/core/`: settings, async SQLAlchemy engine/session, Redis client, AES-GCM/Fernet encryption helpers, structured logging, versioned model pricing config.
- `app/models/`: SQLAlchemy 2.0 ORM models matching [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).
- `app/schemas/`: Pydantic v2 schemas for OpenAI-compatible proxy requests/responses and dashboard REST endpoints.
- `app/providers/`: uniform async adapter interface supporting streaming (`stream=True`) and non-streaming calls across real providers — Week 1 default zero-cost stack uses **Google AI Studio (Gemini API via OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai/`)** and **Ollama local (`http://host.docker.internal:11434/v1` from Docker)**, with extensible adapters for OpenAI/Anthropic later.
- Pricing note: free-tier / local models are also mapped to optional simulated API equivalent rates in `pricing.yaml` so Pareto cost comparisons remain meaningful and clearly labeled.
- `app/services/proxy/`: `httpx` SSE passthrough, TTFT/total latency/proxy overhead timing, daily budget cap check, Redis sliding-window/token-bucket rate limiting, retry/fallback chain, circuit breaker.
- `app/services/pii/`: redaction pipeline masking email, VN/international phone numbers, JWT/API keys, credit card numbers, and basic CCCD before DB write and before Judge invocation.
- `app/services/cache/`: safe `pgvector` semantic cache with scope key, `temperature <= 0.2` guard, TTL, tunable cosine threshold, and exact-entity guard.
- `app/services/router/`: 2-stage router (rule/feature + similarity to hard-case clusters from `eval_results`) and Shadow Mode dispatcher.
- `app/services/eval/`: Tier 1 deterministic checkers, Tier 2 LLM-as-a-Judge (rubric + pairwise position-swap), calibration metrics (Cohen's Kappa, quadratic weighted Kappa, Spearman), Pareto frontier calculation, baseline regression comparator.
- `app/services/datasets/`: dataset CRUD, JSON/CSV/JSONL import, 1-click trace promotion with lineage tracking (`source_trace_id`).
- `app/services/embeddings/`: provider-agnostic 768-dim embedding generator supporting **Ollama `nomic-embed-text`** (native 768-dim, free/offline) and **Gemini `gemini-embedding-001`** (`dimensions=768`, L2-normalized to unit length after MRL truncation). Every vector row stores `embedding_model`, and cache/cluster queries strictly filter by `embedding_model` because two 768-dim models inhabit incompatible vector spaces.
- `app/api/v1/`: FastAPI routers (`/v1/chat/completions`, `/api/*`, SSE progress endpoints).
- `alembic/`: async database migrations.

### `apps/worker` — ARQ Async Workers
- Keeps the repo lean for 1 developer by importing shared ORM models, providers, PII redaction, and eval services from `apps/api/app` via shared Docker build context (`PYTHONPATH=/app/apps/worker:/app/apps/api`). Package is named `worker_app/` (avoiding collision with `apps/api/app`).
- Jobs planned in `worker_app/jobs/`:
  - `trace_ingest`: persist trace rows asynchronously (implemented in Week 1; batch embeddings added later).
  - `eval_run`: parallel dataset replay with concurrency semaphore, exponential backoff, per-item checkpointing (1 timeout never kills the whole run), and SSE progress publishing via Redis pub/sub.
  - `shadow_eval`: asynchronously execute shadow model call, run judge, store linked trace (`shadow_of_trace_id`).

### `apps/web` — Next.js App Router Dashboard
- Pages organized under `src/app/(dashboard)/`:
  - `overview/`: cost savings, pass rate summary, proxy overhead `p50`/`p95`.
  - `projects/`: workspace config, encrypted provider keys, virtual API keys, daily budget cap.
  - `traces/`: filterable trace table (TanStack Table), timing/detail drawer, 1-click "Save to Dataset".
  - `datasets/`: golden dataset CRUD, version view, JSON/CSV/JSONL import.
  - `evals/`: launch eval run, live SSE progress bar, Side-by-Side Diff View (pass→fail / fail→pass).
  - `calibration/`: rapid keyboard labeling UI (`1–5` / `P` / `F`), Cohen's Kappa & Spearman display.
  - `routing/`: Pareto Frontier scatter chart (Recharts), versioned routing policy editor, Shadow Mode report, semantic cache threshold/TTL controls.

### `packages/cli` — CI/CD Regression Gate
- Standalone lightweight Python script (~200 LOC) calling the backend Eval API, polling/streaming until completion, checking thresholds (`max_quality_drop`, `max_p95_latency_ms`, `max_cost_delta`), printing summary + diff link, and exiting `1` on regression.

## 3. Five Technical Depth Pillars

1. **Non-blocking Streaming Proxy Telemetry**
   - Supports regular JSON and SSE (`stream: true`) with exact TTFT and total latency measurement.
   - Records `proxy_overhead_ms` separately (target: `< 15–30 ms` without semantic search, `< 50 ms` with cache).
   - Enqueues traces to Redis / background task in a `finally` block after stream completion so telemetry never blocks client tokens.
   - Basic circuit breaker + fallback chain on HTTP `429`, `5xx`, and timeouts.

2. **Safe Semantic Cache**
   - Strict scope key: `(project_id, system_prompt_hash, tools_hash, policy_version)`.
   - Only eligible when `temperature <= 0.2`.
   - Enforces TTL, tunable cosine similarity threshold (default `0.94`), and matching `embedding_model`.
   - **Exact-entity guard**: extracts numbers, currency amounts, dates, UUIDs, and ID-like tokens from both incoming prompt and cached prompt; rejects cache hit if entities mismatch.

3. **Eval Engine & Judge Calibration**
   - **Tier 1 (Deterministic — free, executed first)**: JSON Schema / Pydantic validation, regex, exact/substring match, `tool_calls` name & schema check, latency/cost bounds.
   - **Tier 2 (LLM-as-a-Judge)**: rubric scoring (`1–5`) with mandatory `rationale`, plus pairwise A/B comparison with **position-swap** (A,B and B,A) to detect and reduce position bias.
   - **Human Calibration**: label `30–50` items (`P`/`F` or `1–5`), compute Cohen's Kappa (binary) / quadratic weighted Kappa + Spearman correlation (`1–5`).

4. **2-Stage Model Router + Shadow Mode**
   - **Stage 1 (Rule/Feature)**: routes requests with `tools`, large context length, complex JSON schema instructions, or configured keywords to strong tier.
   - **Stage 2 (Embedding Similarity)**: measures similarity against clusters of cases that previously failed on cheap models in `eval_results`.
   - **Shadow Mode**: samples `X%` of live requests, dispatches cheap/candidate model silently (user only receives primary response), scores via judge asynchronously, logs `shadow_of_trace_id`, and estimates cost savings vs quality retention.

5. **CI/CD Regression Gate & PII Redaction**
   - Deterministic PR gating via exit codes in GitHub Actions (`.github/workflows/eval-gate.yml`).
   - PII redaction runs strictly *before* persisting traces to PostgreSQL and *before* forwarding content to any LLM Judge (especially important when using Google AI Studio free tier, where non-paid inputs may be used to improve Google products — use synthetic/benchmark or PII-redacted data only).

## 4. Runtime & Local Environment Notes

- Detected local tools during planning: `git`, `python 3.14.8`, `node v24.14.0`, `npm`, `docker 29.10.1` (`uv` and `pnpm` not installed).
- Confirmed setup: run `apps/api` and `apps/worker` inside Docker using `python:3.12-slim` alongside `pgvector/pgvector:pg16` and `redis:7-alpine` to avoid wheel compatibility issues on local `python 3.14.8`. Use `npm` (bundled with `node v24.14.0`) for `apps/web` (`uv` and `pnpm` are optional).
