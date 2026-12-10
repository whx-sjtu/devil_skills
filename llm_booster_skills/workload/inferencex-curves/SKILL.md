---
name: inferencex-curves
description: Build InferenceX/InferenceMAX-style serving comparison charts — token throughput per chip vs P90 interactivity, and tokens-per-$1 TCO — from an aiperf sweep, a GitHub Actions sweep run, or the InferenceX public API, with every series Pareto-reduced. Use when asked to "画性能对比曲线", "画对比图", "plot throughput vs interactivity", "compare ATOM against vLLM/SGLang/B200/GB200", "draw the Pareto / optimal-only frontier", "plot the TCO curve", or to refresh an existing comparison chart with a new sweep. Do NOT use for single-run kernel timings or profiler trace analysis.
version: 1.0.0
scope: AgentX / fixed-ISL sweeps measured with aiperf (ATOM, vLLM, SGLang); reference data from the InferenceX public API
last_updated: 2026-09-17
---

## Path convention

**In this repository** the skill lives at **`SKILL/workload/inferencex-curves/`**:
`SKILL.md` is the doc, `scripts/` holds the four tools, `references/` the metric and
API details, `examples/` a worked case. Paths below are repo-relative — run them
from the repo root.

## What this produces

`plot_curves.py` renders **two charts by default** — token throughput per chip
against each of the two interactivity definitions, which is the pair the
InferenceX site publishes and the pair you almost always want:

| Default chart | x axis | y axis |
|---|---|---|
| `<prefix>tput_vs_e2e_norm_interactivity.png` | P90 E2E normalized interactivity (includes TTFT) | tok/s/chip |
| `<prefix>tput_vs_interactivity.png` | P90 interactivity (decode only) | tok/s/chip |

A config needs no `charts` block to get them — just `title_prefix` (goes in the
titles) and optionally `out_prefix` (goes in the filenames).
`plot_tco.py` adds the tokens-per-$1 chart when the config carries a `tco` block.

**Other axes are opt-in.** Every converted point carries `p90_intvty`,
`p90_e2e_norm`, `tput_per_chip`, `output_tput_per_chip`, `p90_ttft_ms` and
`p90_e2el_s`; writing a `charts` block replaces the defaults and lets any of them
be `x_key` or `y_key`. When the good end of an axis is the low one (TTFT, latency),
say so with `"x_better": "lower"` — the Pareto reduction assumes higher-is-better
and would otherwise crown the slowest configuration. Snippet and full key list in
[references/config.md](references/config.md).

## Read this before plotting anything

1. **Two interactivity definitions exist and they are not interchangeable.**
   `p90_intvty = 1/p90(ITL)` is decode speed and excludes TTFT;
   `p90_e2e_norm = 1/p90(latency/output_tokens)` includes it. A curve moves a long
   way sideways between them. Never put one series on one definition and another
   series on the other — plot both charts instead.
2. **Pareto-reduce every series, or none.** The "Optimal Only" view drops any point
   beaten on both axes at once. Applying it to one side only flatters whoever swept
   more concurrency points.
3. **Per-chip means divide by the GPUs actually serving**, not by the node. Pass
   `--gpus`; the API's `tput_per_gpu` is already per-chip.
4. **Concurrency is agent clients, not batch size.** AgentX is closed-loop: a faster
   configuration completes more requests and sees a slightly different workload mix,
   most visibly at low concurrency. Never report throughput without an
   interactivity axis next to it.
5. **Forced-acceptance runs are performance-only.** A sweep run with
   `--spec-decode-acceptance-length` / `--spec-decode-acceptance-rate` can be
   plotted, but say so on the chart — those tokens were never verified.

## Inputs you need

| Input | Where it comes from | Required |
|---|---|---|
| Our sweep | a local aiperf result tree, **or** a GitHub Actions run URL, **or** an artifact zip | yes |
| GPU count for that sweep | you — `--gpus` | yes |
| Reference series | fetched live from the InferenceX public API by model slug | optional |
| Which axes | defaults to the two charts above; add a `charts` block (with `x_better` for TTFT-like axes) only to plot something else | no |
| Chart config | copy `examples/kimi_k3_config.json` and edit labels/colors/axis caps | yes |
| `$/chip/hr` per platform | you, only for the TCO chart | TCO only |

## Workflow

```bash
S=SKILL/workload/inferencex-curves/scripts

# 1. reference series: what exists, then pull it
python3 $S/fetch_reference.py --model Kimi-K3 --list
python3 $S/fetch_reference.py --model Kimi-K3 --hardware mi355x --hardware b200 \
    --cache-dir raw/ --out ref_series.json

# 2a. our sweep, from a local aiperf tree
python3 $S/aiperf_to_series.py --root results/my-sweep --gpus 8 --out our_series.json

# 2b. or our sweep, straight from a CI run (artifacts are downloaded and unpacked)
python3 $S/github_run_to_series.py --url <actions run or job URL> --list
python3 $S/github_run_to_series.py --url <actions run or job URL> \
    --artifact 'agentic_*conc[0-9]*' --gpus 8 --out our_series.json

# 3. config, then render
cp SKILL/workload/inferencex-curves/examples/kimi_k3_config.json chart.json
python3 $S/plot_curves.py --config chart.json
python3 $S/plot_tco.py   --config chart.json
```

`--dry-run` on either plot script prints each series' Pareto point count, peak and
concurrency list without rendering. That summary is the text version of the chart:
diff it between runs, and use it to sanity-check a series before spending a render.

## Prompts that should land here

- "把这次 sweep 的结果和 vLLM、B200 画成对比曲线"
- "plot our Kimi-K3 AgentX sweep against the InferenceX reference curves"
- "用这个 CI run 的结果画图: https://github.com/OWNER/REPO/actions/runs/123"
- "refresh the GLM-5.2 comparison chart with today's public numbers"
- "画一下 TCO 曲线，MI355X 按 $1.50/chip/hr"

- "横轴用 P90 TTFT，纵轴还是 tok/s/chip，画一张"

A useful prompt names three things: **which sweep** (path, run URL, or zip),
**how many GPUs served it**, and **who to compare against** (model slug plus the
hardware/framework you want as reference). Add a fourth only when you want
something other than the default axes — say which metric goes on which axis, and
the skill will set the Pareto direction for it. Everything else has a default.

## Other models

Nothing in the skill is Kimi-K3 specific — the example just happens to use it.
`fetch_reference.py --model <slug> --list` is the discovery step for any model:

```bash
python3 $S/fetch_reference.py --model GLM-5.2 --list
#  84 rows for GLM-5.2 (benchmark_type=agentic_traces)
#    b300_sglang             16 rows   conc [1, 4, 8, 12, 16, 20, 24, 28, 32, 40, 48]
#    mi355x_atom              7 rows   conc [1, 2, 4, 8, 10]
#    mi355x_sglang           15 rows   conc [1, 2, 4, 8, 10, 12, 16]
#    …
```

Use the **display slug** (`Kimi-K3`, `GLM-5.2`, `DeepSeek-R1-0528`, `gpt-oss-120b`),
not the internal one — the API answers `{"error":"Unknown model"}` for `glm5.2`.

**Fixed-ISL models** (`--benchmark-type single_turn`) need two extra things:

- **Pin the shape** with `--isl 1024 --osl 1024`. One hardware+framework pair
  carries several ISL/OSL combinations, and a curve drawn through all of them is
  three different workloads in a trench coat. Without a pin the script keys series
  by shape as well and says so, rather than merging them silently.
- **`--no-derived`**, because `p90_e2e_norm` comes from an agentic-only endpoint.
  The decode-only chart still renders; the e2e-norm one simply has no points and
  says so.

Our own side needs nothing model-specific: `aiperf_to_series.py` and
`github_run_to_series.py` read whatever the sweep produced.

## Environment

- **Rendering needs matplotlib**; the data scripts are pure stdlib and run anywhere.
  If the container lacks it: `python3 -m venv /tmp/venv && /tmp/venv/bin/pip install matplotlib`,
  then run the plot scripts with `/tmp/venv/bin/python`. `--dry-run` never needs it.
- **Hosts without direct egress** need `HTTPS_PROXY` exported for
  `fetch_reference.py` and `github_run_to_series.py`; both report the proxy value
  in their connection errors.
- **`github_run_to_series.py` needs a GitHub token** — artifact download requires one
  even on public repos. It uses `--token`, then `$GITHUB_TOKEN`, then `$GH_TOKEN`,
  then `gh auth token`. With none of those, download the zip from the run page by
  hand and pass `--zip`.

## Config

Series and charts are data, not code — the scripts contain no model name. Copy
[examples/kimi_k3_config.json](examples/kimi_k3_config.json); full field list in
[references/config.md](references/config.md).

Colours: the four example series were checked for deuteranopia separation against
the `#0d0f12` background. If you add or recolour series, re-check rather than
picking by eye — the red/pink pair in this deck is only ~5 ΔE apart under
deuteranopia, which is why every curve carries a written label instead of relying
on hue alone.

## Smoke test

```bash
python3 SKILL/workload/inferencex-curves/scripts/plot_curves.py \
    --config SKILL/workload/inferencex-curves/examples/kimi_k3_config.json --dry-run
```

should reproduce the first half of
[examples/expected_dry_run.txt](examples/expected_dry_run.txt). The example data is
a pinned snapshot (public API, 2026-09-17, plus one public CI sweep), so any
difference means a code change, not new numbers.

## Reference

- [references/metrics.md](references/metrics.md) — exact definitions and how each
  field is derived from aiperf artifacts
- [references/api.md](references/api.md) — InferenceX endpoints and the GitHub
  Actions artifact path
- [references/config.md](references/config.md) — config schema
