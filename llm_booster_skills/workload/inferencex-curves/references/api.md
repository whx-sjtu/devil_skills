# InferenceX public API

Base URL `https://inferencex.semianalysis.com`. No auth. Responses are gzipped —
`fetch_reference.py` handles that; a bare `curl` needs `--compressed`.
The OpenAPI document is at `/api/openapi.json` (note: `/api/openapi.json`, not
`/api/v1/openapi.json`, which 404s). Check it when a field looks wrong — the
contract below was verified on 2026-09-17 but the site ships changes.

## Endpoints this skill uses

### `GET /api/v1/benchmarks?model=<slug>`

One row per (hardware, framework, config, concurrency).

| Param | Notes |
|---|---|
| `model` | required; slug such as `Kimi-K3`, `GLM-5`, `DeepSeek-R1-0528`, `gpt-oss-120b` |
| `date` | `YYYY-MM-DD`, as-of snapshot |
| `exact` | require that exact date |
| `runId` / `exactRun` | pin a specific run |
| `view=calculator` | trimmed rows; requires `sequence` |
| `sequence` | `1k/1k`, `1k/8k`, `8k/1k`, `agentic-traces` (only with `view=calculator`) |
| `powerValid=strictV2` | keep only power-valid rows |

Row fields used here: `id`, `hardware`, `framework`, `benchmark_type`, `conc`,
`metrics.p90_intvty`, `metrics.tput_per_gpu`. Also present and often useful:
`precision`, `spec_method`, `disagg`, `decode_tp`, `num_decode_gpu`, `image`,
`date`, `run_url`, plus a large `metrics` block (`p90_ttft`, `p90_itl`,
`server_gpu_cache_hit_rate`, `total_tput_tps`, …).

`model` takes the **display slug** — `Kimi-K3`, `GLM-5.2`, `DeepSeek-R1-0528`,
`gpt-oss-120b`. The internal slugs that `/api/v1/availability` reports (`kimik3`,
`glm5.2`, `dsr1`) are rejected with `{"error":"Unknown model"}`. Use
`/api/v1/availability` to see which models, hardware and `benchmark_type` values
have data at all, then `fetch_reference.py --list` to see the series.

Two benchmark types matter: `agentic_traces` (AgentX) and `single_turn` (fixed
ISL/OSL). Single-turn rows carry real `isl`/`osl` values and one
hardware+framework pair spans several shapes, so filter with `--isl/--osl`;
without a filter the fetcher keys each series by shape too rather than drawing one
curve through several workloads. `p90_e2e_norm` is agentic-only — pass
`--no-derived` for single-turn and expect that chart to be empty.

Filter to `benchmark_type == "agentic_traces"` for AgentX. Kimi-K3 on 2026-09-17
carried 97 agentic rows across `b200_dynamo-vllm`, `b300_vllm`, `gb200_dynamo-vllm`,
`gb300_dynamo-vllm`, `h200_vllm`, `mi355x_atom`, `mi355x_vllm`.

### `GET /api/v1/derived-agentic-metrics?ids=<comma separated>`

Returns `p75_e2e_norm_intvty` and `p90_e2e_norm_intvty` per result id. **Cap: 200
ids per call** (deduplicated) — `fetch_reference.py` batches automatically.
This metric does not exist on the benchmark row; it has to come from here.

## Other endpoints, for when a chart raises a question

| Endpoint | Use |
|---|---|
| `/api/v1/availability` | which model/hardware/date combinations have data at all |
| `/api/v1/agentic-aggregates?ids=` | ISL/OSL, KV-cache utilisation, prefix-hit percentiles (≤200 ids) |
| `/api/v1/trace-histograms?ids=` | raw ISL/OSL sample arrays |
| `/api/v1/benchmarks/history?model=&benchmarkType=agentic_traces` | the same series over time |
| `/api/v1/benchmark-siblings?id=` | the rest of the sweep a row belongs to |
| `/api/v1/request-timeline?id=`, `/api/v1/trace-server-metrics?id=` | per-run diagnostics |
| `/api/v1/server-log?id=&file=` | their server logs |

## GitHub Actions sweep runs

`github_run_to_series.py` reads a CI sweep through the GitHub REST API:

| Call | Purpose |
|---|---|
| `GET /repos/{owner}/{repo}/actions/runs/{run_id}` | run name, branch, status |
| `GET /repos/{owner}/{repo}/actions/runs/{run_id}/artifacts?per_page=100` | artifact list |
| `GET /repos/{owner}/{repo}/actions/artifacts/{id}/zip` | the artifact itself |

Three things bite here:

- **A token is required even for public repos.** The zip endpoint 401s without one,
  and unauthenticated API calls are rate-limited into uselessness.
- **The zip endpoint 302s to blob storage, which rejects the GitHub token.** urllib
  replays headers across redirects, so the `Authorization` header has to be dropped
  when the host changes — the script does this; a hand-rolled `curl -L -H "Authorization: ..."`
  will fail with `InvalidAuthenticationInfo`.
- **Artifact names are the only routing information.** A sweep publishes one
  artifact per concurrency (plus server logs, GPU metrics, eval results), so select
  with a glob (`--artifact 'agentic_*conc[0-9]*'`) rather than downloading everything;
  the script refuses selections over `--max-mb` (512 by default).

Inside a sweep artifact the script looks for `*/aiperf_artifacts/profile_export_aiperf.json`
at any depth and reduces each match exactly the way `aiperf_to_series.py` does. When
an artifact has none (a server-log bundle, say), it prints the file names it found
instead of failing silently.

## Proxy

On a host without direct egress, export `HTTPS_PROXY` (and `HTTP_PROXY`) before
running either fetch script; both print the proxy value they saw when a connection
fails, so a missing tunnel is distinguishable from an API change.
