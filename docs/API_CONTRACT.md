# Planned API Contract — ParetoLLM

> Contract draft for Weeks 1–7. Exact Pydantic schemas will be implemented inside `apps/api/app/schemas/` starting in Week 1.

## A. OpenAI-Compatible Proxy Endpoints

Auth: `Authorization: Bearer <virtual_api_key>` (e.g., `pllm_live_...`, resolved via hashed lookup in `api_keys`).

- `POST /v1/chat/completions`
  - Accepts standard OpenAI Chat Completions payload (`model`, `messages`, `temperature`, `tools`, `tool_choice`, `stream`, `max_tokens`, etc.).
  - Optional routing override headers: `X-Route-Policy-Version`, `X-Cache-Bypass: true`, `X-Eval-Tag`.
  - Streams standard SSE (`data: {...}\n\n` ending in `data: [DONE]\n\n`) when `stream: true`.
  - Response headers expose metadata for debugging: `X-Trace-Id`, `X-Model-Used`, `X-Cache-Hit`, `X-Route-Reason`.
- `GET /v1/models`
  - Returns configured model aliases and active virtual routing models (e.g., `auto`).

## B. Internal Dashboard REST & SSE API (`/api`)

### Projects & Virtual Keys (Week 2)
- `GET /api/projects` / `POST /api/projects` / `PATCH /api/projects/{project_id}`
- `PUT /api/projects/{project_id}/provider-keys` (encrypts with Fernet/AES-GCM; write-only)
- `GET /api/projects/{project_id}/api-keys` / `POST /api/projects/{project_id}/api-keys` / `DELETE /api/api-keys/{key_id}`

### Traces & 1-Click Promotion (Weeks 2–3)
- `GET /api/traces` — pagination + filters (`project_id`, `model_used`, `status`, `cache_hit`, `is_shadow`, `min_latency_ms`, `min_cost_usd`, `date_from`, `date_to`).
- `GET /api/traces/{trace_id}` — redacted messages, output, timing breakdown (`ttft_ms`, `total_latency_ms`, `proxy_overhead_ms`), shadow trace pair if available.
- `POST /api/traces/{trace_id}/promote` — creates a `dataset_item` referencing `source_trace_id` with editable `expected_output`, `assertions_json`, `rubric`, `difficulty_tag`.

### Datasets (Week 3)
- `GET /api/datasets` / `POST /api/datasets` / `GET /api/datasets/{dataset_id}`
- `POST /api/datasets/{dataset_id}/items`
- `POST /api/datasets/{dataset_id}/import` — accepts JSON, JSONL, or CSV upload.
- `PATCH /api/dataset-items/{item_id}` / `DELETE /api/dataset-items/{item_id}`

### Eval Runs & Live Progress (Week 4)
- `POST /api/eval-runs`
  - Payload: `dataset_id`, `prompt_version`, `candidate_models[]`, `judge_model`, `rubric_version`, `use_position_swap`, optional `baseline_run_id`, optional CI `gate_thresholds`:
    ```json
    {
      "max_quality_drop": 0.02,
      "max_p95_latency_ms": 2500,
      "max_cost_delta_pct": 10
    }
    ```
  - Enqueues ARQ job and returns `202 Accepted` with `eval_run_id`.
- `GET /api/eval-runs` / `GET /api/eval-runs/{eval_run_id}` (includes aggregate metrics + CI gate verdict `pass`/`fail` + violations list).
- `GET /api/eval-runs/{eval_run_id}/results` — per-item rows for Side-by-Side Diff View (filterable by `pass_to_fail`, `fail_to_pass`, `model`).
- `GET /api/eval-runs/{eval_run_id}/events` — SSE stream (`progress`, `item_completed`, `completed`, `failed`).

### Human Calibration & Pareto (Week 5)
- `GET /api/eval-runs/{eval_run_id}/calibration-queue` — sample `30–50` items prioritized for labeling.
- `POST /api/eval-results/{result_id}/label` — body: `{ "pass": true, "score": 4 }`.
- `GET /api/eval-runs/{eval_run_id}/calibration-metrics` — returns `n_labeled`, `cohens_kappa` (binary), `weighted_kappa` (`1–5`), `spearman_rho`, and confusion matrix.
- `GET /api/eval-runs/{eval_run_id}/pareto` — returns candidate points `(model, pass_rate, avg_score, cost_per_1k_req, p50_latency_ms, p95_latency_ms, is_pareto_optimal)`.

### Routing Policies & Shadow Mode (Week 6)
- `GET /api/routing-policies` / `POST /api/routing-policies` (creates new version `vN`).
- `POST /api/routing-policies/{policy_id}/activate` — sets `is_active = true` atomically per project.
- `GET /api/shadow/report?project_id=...&policy_version=...` — compares primary vs shadow traces (estimated cost delta %, quality retention %, latency delta, disagreements sample).

## C. CI/CD Gate CLI Contract (`packages/cli`, Week 7)

- Command invokes `POST /api/eval-runs` with `--baseline-run-id`, `--max-quality-drop`, `--max-p95-latency-ms`, `--max-cost-delta-pct`.
- Streams or polls until terminal status.
- Exit codes:
  - `0`: Gate passed.
  - `1`: Regression threshold violated (prints Markdown summary table + link to Diff View URL).
  - `2`: Runtime/network/auth error.
