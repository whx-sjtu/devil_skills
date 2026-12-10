# Metric definitions

Every number on these charts has exactly one definition. Where our pipeline and
the InferenceX API disagree on naming, this file is the mapping.

## The two interactivity axes

| Field | Definition | Includes TTFT? | Our source | API source |
|---|---|---|---|---|
| `p90_intvty` | `1 / p90(inter-token latency)` | no | `inter_token_latency.p90` from `profile_export_aiperf.json`, unit-scaled to seconds | `metrics.p90_intvty` |
| `p90_e2e_norm` | `1 / p90(request_latency / output_tokens)` | yes | recomputed from `profile_export.jsonl` | `/api/v1/derived-agentic-metrics` → `p90_e2e_norm_intvty` |

Both are tok/s/user. The decode-only figure is always the larger of the two; the
gap between them is how much TTFT costs the user.

**Why `p90_e2e_norm` cannot come from the aggregated export.** It is a percentile
*of a ratio*. `p90(e2el) / p90(osl)` is a different number — the request with the
90th-percentile latency is generally not the one with the 90th-percentile output
length. The ratio has to be formed per request first, which means walking
`profile_export.jsonl` and skipping records where `metadata.benchmark_phase !=
"profiling"` or `metadata.was_cancelled` is set, exactly as the aggregate export
does. This is why the same metric is a second API call on the reference side: the
site computes it from raw samples too.

## Throughput

| Field | Definition | Our source | API source |
|---|---|---|---|
| `tput_per_chip` | (input + output) tokens/s ÷ serving GPUs | `effective_total_throughput.avg / --gpus` | `metrics.tput_per_gpu` |

Falls back to `input_token_throughput + output_token_throughput` when
`effective_total_throughput` is absent (older aiperf exports).

Output-only throughput exists too (`output_token_throughput`, `output_tput_per_gpu`)
and is roughly an order of magnitude smaller on agentic traces, where prompts
dominate. Don't compare one against the other; the charts use the total.

## TCO

```
tokens/$ = total_tput_tps * 3600 / (gpus * $/chip/hr)
         = tput_per_chip   * 3600 / $/chip/hr
```

The GPU count cancels, so a series needs only its rental rate. `plot_tco.py`
derives the y values at render time from `tco_rate`, so the two sides of a
comparison cannot end up priced differently by accident. Rates used on 2026-09-07:
B200 $1.73/chip/hr, MI355X $1.50/chip/hr.

## Pareto ("Optimal Only")

A point survives if no other point in *its own series* beats it on both axes at
once. Implemented once in `plot_curves.pareto()` and imported by `plot_tco.py`.
Applied to every series or none — a frontier on one side and raw points on the
other is not a comparison.

## Closed-loop caveats

AgentX replays traces against a fixed number of concurrent agent clients, not a
fixed request set. Consequences worth stating in any writeup:

- A faster configuration completes more requests in the same window and therefore
  sees a slightly different workload mix. Most visible at low concurrency.
- Concurrency labels on the points are agent clients, not server batch size.
- Throughput alone is meaningless here; always pair it with an interactivity axis
  and, when the audience cares about tail behaviour, p90 TTFT.
- Synthetic/forced acceptance runs (`--spec-decode-acceptance-length`) are
  performance-only. Never source an accuracy claim from the same run.
