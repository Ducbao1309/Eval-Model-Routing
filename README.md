# ParetoLLM — LLMOps Eval & Model-Routing Studio

> **Project status:** Week 1 MVP scaffolded (Docker Compose + Postgres/pgvector + Redis + FastAPI streaming proxy + ARQ worker + seed & smoke test)

A self-hosted, open-source **closed-loop Eval-to-Router** platform that connects live LLM traffic, PII-safe golden datasets, calibrated evaluation, semantic caching, model routing, and CI/CD regression gating — with a 1-line `base_url` change.

## Why This Project? (Comparison & Trade-offs)

| Tool | Strength | Gap Addressed Here |
| :--- | :--- | :--- |
| **LiteLLM** | Unified routing & proxy | Does not verify whether cheaper models degrade quality on *your* real data |
| **Langfuse** | Rich observability & tracing | Error trace → golden dataset → cheap-model validation → routing policy loop is fragmented |
| **Promptfoo** | Static YAML evals | Not connected directly to live proxy traffic, Shadow Mode, or semantic cache |
| **This Studio** | **Closed-loop Eval-to-Router** | Single loop: Proxy traffic → 1-click dataset → parallel calibrated eval → Pareto routing policy + Shadow Mode + PR gate |

## Closed-Loop Workflow

1. **Drop-in Proxy** — Send production/dev requests through an OpenAI-compatible proxy (`POST /v1/chat/completions`) with PII redaction, non-blocking SSE telemetry, rate limits, daily budget caps, and fallback chains.
2. **1-Click Trace Promotion** — Turn failing, slow, or expensive traces into versioned Golden Dataset items with deterministic assertions and rubrics.
3. **Calibrated Parallel Eval** — Replay datasets across frontier, mid, and small/local models using Tier 1 deterministic checks and Tier 2 LLM-as-a-Judge (with pairwise position-swap and human-label calibration via Cohen's Kappa / Weighted Kappa & Spearman).
4. **Pareto Routing, Shadow Mode & CI Gate** — Visualize Cost vs Quality vs Latency Pareto frontier, enable a 2-stage router + entity-guarded semantic cache, validate safely via Shadow Mode, and fail GitHub PRs on regressions via CLI.

## Tech Stack

- **Frontend (`apps/web`)**: Next.js (App Router, TypeScript), Tailwind CSS, `shadcn/ui`, TanStack Table, Recharts, SSE
- **Backend (`apps/api`)**: Python 3.12 (Docker), FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2, `httpx`
- **Workers (`apps/worker`)**: Redis + ARQ (async parallel replay, LLM Judge, Shadow Mode, batch embeddings)
- **Database (`infra/postgres`)**: PostgreSQL 16 + `pgvector`
- **CLI / CI Gate (`packages/cli`)**: Lightweight Python CLI (~200 LOC) for GitHub Actions

## Repository Structure

```text
.
├── apps/
│   ├── api/            # FastAPI proxy gateway, router, cache, eval & dataset REST API + Alembic
│   ├── worker/         # Redis + ARQ async workers
│   └── web/            # Next.js App Router dashboard
├── packages/
│   └── cli/            # Python CLI for CI/CD regression gate
├── datasets/
│   ├── benchmark/      # Versioned benchmark dataset (150–200 items, Week 3)
│   └── samples/        # Small sample JSONL/CSV files
├── benchmarks/
│   └── results/        # Measured benchmark outputs (Week 6)
├── scripts/            # Demo seed, 4-mode replay benchmark, proxy overhead test
├── docs/               # Architecture, DB schema, API contract, 8-week roadmap, ADRs
├── infra/postgres/     # Postgres/pgvector init scripts & deployment configs
└── .github/workflows/  # CI & eval-gate workflows (Week 7)
```

## Documentation

- [Architecture & Technical Deep Dive](docs/ARCHITECTURE.md)
- [Database Schema (7 groups / 8 tables)](docs/DATABASE_SCHEMA.md)
- [Planned API Contract](docs/API_CONTRACT.md)
- [8-Week Execution Roadmap](docs/ROADMAP.md)

## Benchmark Results (TBD — Week 6)

| Mode | Pass Rate | Cost / 1k Req | Latency p50 | Latency p95 | Proxy Overhead (p50 / p95) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Always Frontier | TBD | TBD | TBD | TBD | TBD |
| Always Small | TBD | TBD | TBD | TBD | TBD |
| Router Only | TBD | TBD | TBD | TBD | TBD |
| Router + Semantic Cache | TBD | TBD | TBD | TBD | TBD |

## Roadmap Snapshot

- **Week 1**: Foundation & Proxy Gateway MVP (`docker-compose.yml`, streaming SSE, TTFT/cost tracing)
- **Week 2**: Traces Dashboard, encryption, Redis rate limiting, budget cap, fallback, PII redaction
- **Week 3**: Golden Dataset CRUD, import, 1-click promotion, 150–200 benchmark items
- **Week 4**: ARQ async worker, deterministic checks, LLM Judge, SSE progress, Diff View
- **Week 5**: Keyboard Human Calibration UI, Cohen's Kappa / Spearman, Pareto Frontier chart
- **Week 6**: Entity-guarded `pgvector` Semantic Cache, 2-stage Router, Shadow Mode, 4-mode benchmark
- **Week 7**: Python CLI + GitHub Action gate, 1-command `docker-compose`, open-source polish
- **Week 8**: Live sandbox deploy, 90s demo, user feedback, System Design post & CV packaging
