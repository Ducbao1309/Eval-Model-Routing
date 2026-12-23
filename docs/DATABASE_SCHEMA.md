# Database Schema — ParetoLLM (PostgreSQL 16 + `pgvector`)

The core schema contains **7 logical groups / 8 physical tables**.

```mermaid
erDiagram
    projects ||--o{ api_keys : has
    projects ||--o{ traces : logs
    projects ||--o{ datasets : owns
    projects ||--o{ routing_policies : configures
    datasets ||--o{ dataset_items : contains
    traces |o--o{ dataset_items : promoted_to
    traces |o--o{ traces : shadow_of
    datasets ||--o{ eval_runs : evaluated_by
    eval_runs ||--o{ eval_results : produces
    dataset_items ||--o{ eval_results : scored_in
```

## 1. `projects`
Isolates workspaces and holds security/cost controls.
- `id` (`UUID`, PK)
- `name` (`TEXT`, NOT NULL)
- `slug` (`TEXT`, UNIQUE, NOT NULL)
- `daily_budget_usd` (`NUMERIC(12,6)`, nullable)
- `pii_policy_json` (`JSONB`, NOT NULL, default rules for email/phone/JWT/API key/card/CCCD)
- `provider_api_keys_encrypted` (`JSONB` or `BYTEA`, encrypted via Fernet / AES-GCM using `MASTER_ENCRYPTION_KEY`; never returned in API GET responses)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)

## 2. `api_keys`
Virtual API keys passed by client apps to the proxy.
- `id` (`UUID`, PK)
- `project_id` (`UUID`, FK → `projects.id`)
- `name` (`TEXT`, NOT NULL)
- `key_prefix` (`TEXT`, NOT NULL — e.g., first 8 chars for UI lookup)
- `key_hash` (`TEXT`, UNIQUE, NOT NULL — SHA-256 hash; raw key shown only once on creation)
- `rate_limit_rpm` (`INTEGER`, NOT NULL, default e.g. `60`)
- `is_active` (`BOOLEAN`, NOT NULL, default `true`)
- `last_used_at` (`TIMESTAMPTZ`, nullable)
- `created_at` (`TIMESTAMPTZ`)

## 3. `traces`
Immutable log of every proxied and shadow request.
- `id` (`UUID`, PK)
- `project_id` (`UUID`, FK → `projects.id`)
- `api_key_id` (`UUID`, FK → `api_keys.id`, nullable)
- `policy_version` (`INTEGER` or `TEXT`, nullable)
- `prompt_hash` (`TEXT`, NOT NULL — SHA-256 of normalized redacted prompt)
- `system_prompt_hash` (`TEXT`, nullable — part of semantic cache scope key)
- `tools_hash` (`TEXT`, nullable — part of semantic cache scope key)
- `temperature` (`DOUBLE PRECISION`, nullable)
- `redacted_messages` (`JSONB`, NOT NULL — PII-masked before insert)
- `output` (`TEXT` or `JSONB`, nullable — PII-masked if needed)
- `model_requested` (`TEXT`, NOT NULL)
- `model_used` (`TEXT`, NOT NULL)
- `route_reason` (`TEXT`, NOT NULL — e.g., `rule:tools`, `embed:hard_case`, `cache_hit`, `fallback:429`, `shadow`)
- `cache_hit` (`BOOLEAN`, NOT NULL, default `false`)
- `input_tokens` (`INTEGER`, NOT NULL, default `0`)
- `output_tokens` (`INTEGER`, NOT NULL, default `0`)
- `cost_usd` (`NUMERIC(12,8)`, NOT NULL, default `0`)
- `ttft_ms` (`DOUBLE PRECISION`, nullable)
- `total_latency_ms` (`DOUBLE PRECISION`, NOT NULL)
- `proxy_overhead_ms` (`DOUBLE PRECISION`, nullable — tracks overhead separate from upstream LLM time)
- `status` (`TEXT`, NOT NULL — `ok`, `error`, `timeout`, `cancelled`, `budget_exceeded`)
- `error_code` (`TEXT`, nullable)
- `shadow_of_trace_id` (`UUID`, FK → `traces.id`, nullable — links shadow run back to live trace)
- `embedding` (`vector(768)`, nullable — fixed 768-dim for Ollama `nomic-embed-text` or Gemini `gemini-embedding-001` with `dimensions=768` + L2 normalization)
- `embedding_model` (`TEXT`, nullable — required filter in every similarity query so Gemini 768 and `nomic-embed-text` 768 vectors are never mixed)
- `created_at` (`TIMESTAMPTZ`, NOT NULL)

**Key indexes:**
- `(project_id, created_at DESC)`
- `(project_id, system_prompt_hash, tools_hash, policy_version, created_at DESC)` for scoped semantic cache lookup
- `(shadow_of_trace_id)` partial index `WHERE shadow_of_trace_id IS NOT NULL`
- `pgvector` HNSW index (`vector_cosine_ops`) on `embedding` once populated (note: evaluate pre-filtering selectivity with partial/iterative scan in pgvector `>= 0.8`)

## 4. `datasets`
Logical golden dataset container & version metadata.
- `id` (`UUID`, PK)
- `project_id` (`UUID`, FK → `projects.id`)
- `name` (`TEXT`, NOT NULL)
- `description` (`TEXT`, nullable)
- `version` (`TEXT`, NOT NULL, default `v1`)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)

## 5. `dataset_items`
Individual golden test cases with optional production lineage.
- `id` (`UUID`, PK)
- `dataset_id` (`UUID`, FK → `datasets.id` ON DELETE CASCADE)
- `input_messages` (`JSONB`, NOT NULL)
- `expected_output` (`TEXT` or `JSONB`, nullable)
- `assertions_json` (`JSONB`, NOT NULL, default `[]` — deterministic rules: JSON schema, regex, exact/substring, `tool_calls`, latency/cost budget)
- `rubric` (`TEXT`, nullable)
- `difficulty_tag` (`TEXT`, nullable — `easy`, `medium`, `hard`)
- `task_tag` (`TEXT`, nullable — e.g., `classification`, `json_extraction`, `rag_qa`, `tool_call`)
- `source_trace_id` (`UUID`, FK → `traces.id`, nullable — 1-click trace promotion lineage)
- `created_at` (`TIMESTAMPTZ`)

## 6. `eval_runs`
One benchmark/comparison execution across candidate models.
- `id` (`UUID`, PK)
- `project_id` (`UUID`, FK → `projects.id`)
- `dataset_id` (`UUID`, FK → `datasets.id`)
- `baseline_run_id` (`UUID`, FK → `eval_runs.id`, nullable — used by CI regression gate)
- `prompt_version` (`TEXT`, NOT NULL)
- `candidate_models` (`JSONB`, NOT NULL — e.g., `["gemini-strong", "gemini-flash-lite", "ollama/qwen2.5:3b"]` matching available free/local tiers)
- `judge_model` (`TEXT`, nullable)
- `rubric_version` (`TEXT`, nullable)
- `use_position_swap` (`BOOLEAN`, NOT NULL, default `false`)
- `status` (`TEXT`, NOT NULL — `queued`, `running`, `completed`, `partial`, `failed`)
- `metrics_json` (`JSONB`, nullable — aggregate pass rate, avg score, p50/p95 latency, cost/1k req per model, Pareto frontier points)
- `total_cost_usd` (`NUMERIC(12,8)`, NOT NULL, default `0`)
- `progress_done` (`INTEGER`, NOT NULL, default `0`)
- `progress_total` (`INTEGER`, NOT NULL, default `0`)
- `started_at`, `finished_at`, `created_at` (`TIMESTAMPTZ`)

## 7. `eval_results`
Per-`(eval_run, dataset_item, model)` execution and scoring outcome.
- `id` (`UUID`, PK)
- `eval_run_id` (`UUID`, FK → `eval_runs.id` ON DELETE CASCADE)
- `dataset_item_id` (`UUID`, FK → `dataset_items.id`)
- `model` (`TEXT`, NOT NULL)
- `output` (`TEXT` or `JSONB`, nullable)
- `deterministic_pass` (`BOOLEAN`, nullable)
- `deterministic_details_json` (`JSONB`, nullable)
- `judge_score` (`DOUBLE PRECISION`, nullable — `1–5` scale)
- `judge_pass` (`BOOLEAN`, nullable)
- `judge_rationale` (`TEXT`, nullable)
- `position_swap_consistent` (`BOOLEAN`, nullable)
- `latency_ms` (`DOUBLE PRECISION`, nullable)
- `input_tokens` (`INTEGER`, nullable)
- `output_tokens` (`INTEGER`, nullable)
- `cost_usd` (`NUMERIC(12,8)`, nullable)
- `human_label` (`TEXT` or `JSONB`, nullable — e.g., `{"pass": true, "score": 4, "labeled_at": "..."}` used to calibrate Judge)
- `error_code` (`TEXT`, nullable)
- `created_at` (`TIMESTAMPTZ`)

**Constraint:** `UNIQUE (eval_run_id, dataset_item_id, model)` (enables safe idempotent checkpointing on worker retries).

## 8. `routing_policies`
Versioned router & cache configuration per project.
- `id` (`UUID`, PK)
- `project_id` (`UUID`, FK → `projects.id`)
- `version` (`TEXT`, NOT NULL — `v1`, `v2`, ...)
- `name` (`TEXT`, NOT NULL)
- `config_json` (`JSONB`, NOT NULL — cheap/strong model tiers, Stage 1 rules, Stage 2 hard-case similarity threshold, semantic cache cosine threshold & TTL, fallback chain, `shadow_ratio`, circuit breaker thresholds)
- `is_active` (`BOOLEAN`, NOT NULL, default `false`)
- `created_at` (`TIMESTAMPTZ`)

**Constraint:** partial unique index ensuring at most one `is_active = true` policy per `project_id`.
