# 8-Week Execution Roadmap — ParetoLLM

> **Golden rule:** Do not build polished UI before the core Proxy + Eval engine runs reliably via CLI/Postman. Every weekend must yield a working milestone.

## Week 1 — Foundation & Proxy Gateway MVP
- Create `docker-compose.yml` (`pgvector/pgvector:pg16`, `redis:7-alpine`, `api`, `worker`).
- Set up `apps/api` (`pyproject.toml`, SQLAlchemy 2.0 async models, Alembic initial migration, `pricing.yaml`).
- Implement `POST /v1/chat/completions` supporting **Google AI Studio (Gemini free tier)** + **Ollama local** (zero-cost student setup: 2 real providers, $0 spend), SSE streaming passthrough, exact TTFT + total latency + token cost calculation (simulated API equivalent tracked in `pricing.yaml` for free/local models), non-blocking trace write.
- Enforce `vector(768)` (`EMBEDDING_DIM=768`) with `embedding_model` separation for `nomic-embed-text` / `gemini-embedding-001`.
- **Docker note:** `apps/api` and `apps/worker` run on `python:3.12-slim`; `apps/web` uses `npm`.
- **Done when:** changing `base_url` in an OpenAI SDK script streams cleanly and saves traces in PostgreSQL.

## Week 2 — Traces Dashboard, Security & Hardening
- Bootstrap `apps/web` (Next.js App Router, TypeScript, Tailwind, `shadcn/ui`, TanStack Table).
- Build project management, virtual API keys, filterable traces table, and timing/detail drawer.
- Add Fernet/AES-GCM provider key encryption, Redis rate limiting, daily budget cap, retry/fallback provider chain + basic circuit breaker, and PII redaction pipeline (email, VN/intl phone, JWT/API keys, card/CCCD).
- **Done when:** requests containing PII are masked before DB storage, and a simulated upstream `500` auto-falls back to the backup model.

## Week 3 — Golden Dataset & 1-Click Trace Promotion
- Implement dataset CRUD, JSON/CSV/JSONL import, and "Save to Dataset" action in Trace Detail (edit expected output, rubric, assertions, difficulty tag).
- Author a real versioned benchmark dataset (`150–200` items in `datasets/benchmark/`): CSKH ticket classification, JSON schema extraction, Q&A with citation, and tool calling (mixed easy/medium/hard).
- **Done when:** a versioned benchmark dataset lives in the repo and supports reproducible eval runs.

## Week 4 — Async Worker & Eval Engine (Tier 1 + Tier 2)
- Build `apps/worker` with ARQ running parallel eval replays (concurrency limit, exponential backoff, per-item checkpointing).
- Implement Tier 1 deterministic checkers (JSON Schema / Pydantic, regex, exact/substring, `tool_calls` schema, latency/cost budget) and Tier 2 LLM-as-a-Judge (rubric `1–5` + rationale + pairwise A/B position-swap).
- Stream eval progress to `apps/web` via SSE and build Side-by-Side Diff View (`pass→fail` / `fail→pass`).
- **Done when:** 100 test cases run stably across 3 models (Frontier vs Mid vs Small) and clearly surface cases where cheaper models fail.

## Week 5 — Human Calibration & Pareto Chart
- Build rapid keyboard labeling UI (`1–5` / `P` / `F`).
- Compute and display Judge–Human Agreement (`Cohen's Kappa`, `Weighted Kappa`, `Spearman`).
- Render Pareto Frontier scatter chart (`cost / 1k req` vs `pass rate`, color/size = `p95 latency`) highlighting optimal configs.
- **Done when:** real numbers prove judge reliability (or expose rubric drift and improve agreement after rubric tuning).

## Week 6 — Semantic Cache, Model Router & Shadow Mode
- Implement `pgvector` semantic cache (scope key, `temperature <= 0.2`, TTL, cosine threshold, exact-entity guard for numbers/dates/IDs/UUIDs).
- Implement 2-stage router (rule/feature + similarity to hard-case clusters from `eval_results`) and Shadow Mode (`shadow_of_trace_id`).
- Run replay benchmark across 4 modes (`Always Frontier`, `Always Small`, `Router Only`, `Router + Semantic Cache`) and measure cache false-hit rate before/after exact-entity guard and proxy overhead `p50`/`p95`.
- **Done when:** real tables are saved in `benchmarks/results/`.

## Week 7 — CI/CD GitHub Action Gate & Open-Source Polish
- Implement `packages/cli` and sample `.github/workflows/eval-gate.yml`.
- Open a test PR intentionally degrading a prompt and confirm the bot fails the GitHub check.
- Polish 1-command `docker-compose`, create demo seed script (30-second first impression), finish `README.md` (90s GIF, architecture diagram, real benchmark table, comparison vs Langfuse/Promptfoo/LiteLLM).

## Week 8 — Live Deploy, Real User Feedback & CV Packaging
- Deploy read-only/sandbox demo (Vercel + Railway/Fly.io/Render + Neon Postgres) and record 90s demo video.
- Collect feedback from 5–10 devs/AI students (VN Discord/Facebook AI communities, Reddit `r/LocalLLaMA` / `r/LLMDevs` with clean English README).
- Publish concise System Design blog post covering trade-offs (save ADR notes in `docs/adr/` along the way) and insert verified metrics into CV bullets.

---

## Real CV Metrics Checklist (Fill Only After Week 6 Run)
- Proxy overhead: `p50 = [X] ms`, `p95 = [Y] ms` (cache off vs cache on)
- Routing & Cache impact: `Always Frontier` vs `Router + Cache` (cost delta %, latency p50 delta %, quality retention %)
- Cache safety: false-hit rate before vs after `exact-entity guard`
- Judge reliability: Cohen's Kappa / Weighted Kappa before vs after rubric tuning + position-swap
