---
name: atom-trace-layer-breakdown
description: Turn ATOM / SGLang torch-profiler Chrome traces into a per-decoder-layer GPU kernel breakdown for prefill and decode, one table row per kernel, labelled with the exact step annotation (prefill[...]/decode[...]/step[EXTEND ...]). Model-agnostic engine + per-model profiles (GLM-5.2 ATOM TP/DCP/MTP, GLM-5.2 SGLang DPA+EP PD-disagg on B200, MiniMax-M3 / M3.1 ATOM) that separate layer kinds such as dense / full-index / shared-index / MoE. Use when the user asks for a layer / kernel breakdown from .pt.trace.json.gz or .trace.json.gz, wants to compare frameworks or hardware layer by layer, or wants to apply the same breakdown to a new model.
---

# Decoder-layer trace breakdown

Produce **one complete decoder layer of GPU kernels** per (phase, layer kind) for a chosen
prefill step and decode step, plus layer- and step-level summaries. Every row carries the
**full step annotation** (batch size, token count and context fields matter; never shorten it).

Tooling (in `scripts/`):

| file | role |
|---|---|
| `layer_breakdown.py` | model-agnostic engine: load trace, select steps, cut layers, classify kernels, write CSVs |
| `profiles/glm52_atom.py` | GLM-5.2 on ATOM: TP, TP+DCP (QREP/PBM/a2a), MTP verify. Kinds `dense_index`, `index`, `shared_index` |
| `profiles/glm52_sglang_dpa.py` | GLM-5.2 on SGLang B200: DPA + EP8, PD-disaggregated prefill / decode nodes |
| `profiles/minimax_m3_atom.py` | MiniMax-M3 on ATOM: kinds `dense_full_attn`, `moe_full_index` (custom layer cut on the attention core) |
| `profiles/minimax_m31_atom.py` | MiniMax-M3.1 on ATOM: kinds `dense_sparse_attn`, `moe_sparse_attn` (M3's layer cut and rules; the indexer is in every layer, so kinds follow the MoE kernels) |

The GLM-5.2 and MiniMax-M3 profiles reproduce their hand-made reference CSVs kernel-for-kernel (0 diffs).
`minimax_m31_atom` has no hand-made reference: on M3.1-Flash TP4 prefill traces it puts every kernel of layers 0-58 in a module, with 17 / 23 / 25 kernels per layer kind.
Writing a profile for another model: [profiles.md](profiles.md).
Topology signatures (TP / DCP / DPA+EP / MTP / M3): [topologies.md](topologies.md).
Traps: [pitfalls.md](pitfalls.md).

## Workflow

```
- [ ] 1. Identify model, framework, topology (server cmd / env / config.json) -> pick or write a profile
- [ ] 2. --list-markers: see which step shapes exist; choose prefill + decode markers
- [ ] 3. Run the breakdown; read the layer-signature printout (kinds, kernel counts, first layer)
- [ ] 4. Fix any UNCLASSIFIED kernels / missing EXPECT modules by editing the profile
- [ ] 5. Sanity checks (below), then deliver CSVs (+ short report if asked)
```

### 1. Profile

Use an existing profile when model + framework + kernel family match. Otherwise copy the
closest one (see [profiles.md](profiles.md)). Check `config.json` for layer count and the
layer-type pattern (`indexer_types`, `first_k_dense_replace`, `mlp_layer_types`,
`sparse_attention_freq`, ...).

### 2. Pick steps

```bash
S=skill/atom-trace-layer-breakdown/scripts
python3 $S/layer_breakdown.py --profile glm52_atom --trace rank_0/<x>.pt.trace.json.gz --list-markers
```

`--list-markers` groups step annotations by shape (context-sum fields stripped) and prints
count and p50 GPU duration. The first load caches events to `<trace>.bdcache.pkl` (a 200 MB
trace takes ~30-50 s once, then ~5 s).

Selection rules (`--prefill` / `--decode`):

| given | meaning |
|---|---|
| full annotation string | exactly that step |
| prefix, e.g. `'decode[bs=26/28 tok=104 d=26 spec=3 '` | every step starting with it (end the prefix with a space to avoid `spec=3x` style matches) |
| nothing | prefill: steps with the largest `tok`/`toks`, median duration; decode: the largest `bs` shape that recurs at least `--min-occ` (5) times |

`--prefill-steps` / `--decode-steps` = `median` (one step), `max`, or `all` (per-kernel-position mean over all
selected steps whose layer has the identical kernel sequence; min/max kept). Defaults:
prefill `median`, decode `all`. User asks for "prefill 16384" -> pick `tok=16384`; "large decode
batch" -> largest recurring `bs`.

### 3. Run

```bash
python3 $S/layer_breakdown.py --profile glm52_atom --trace rank_0/<x>.pt.trace.json.gz \
    --out <dir>/trace-breakdown-rank0/<name> \
    --prefill 'prefill[bs=1 tok=16384 ctx=164864 sqsq=268435456 sqsk=2701131776 sk=164864]' \
    --decode  'decode[bs=26/28 tok=104 d=26 spec=3 '
# PD-disaggregated: separate node traces
python3 $S/layer_breakdown.py --profile glm52_sglang_dpa \
    --prefill-trace <prefill_node_TP0>.trace.json.gz --decode-trace <decode_node_TP0>.trace.json.gz \
    --out <dir>/<name> --prefill 'step[EXTEND bs=1 toks=8192 ' --decode 'step[TARGET_VERIFY bs=4]'
```

Other flags: `--layers 7,8` (report these model layers instead of one per kind),
`--phases prefill` (one phase), `--signatures N` (how many leading layers to print).

Outputs (`<out>_*.csv`):

| file | columns |
|---|---|
| `kernel_breakdown` | phase, **marker (full)**, n_steps, layer_kind, model_layer, kernel_order, module, kernel_name, kernel_time_us, min_us, max_us |
| `module_summary` | phase, marker, layer_kind, model_layer, module, kernels, time_us, pct_of_layer |
| `layer_summary` | every cut layer of the representative step: model_layer, layer_kind, kernels, time_us, pct_of_step |
| `step_summary` | per-kind totals, module totals over all layers, prologue/epilogue, kernel_dur_sum, gpu_annotation_wall |
| `selected_steps` | full annotation, GPU duration, kernels, layers found of every step used (representative = median) |
| `markers` | census of all step shapes in the trace |

No "what does this kernel do" column. If the user wants explanations, put them in the report.

### 4. Read the printout and fix the profile

The run prints, per phase, the first N layers (`L<n> kind kernels us`) and one line per
reported layer. Check:

- layer count = `NUM_LAYERS` (or a few less when the window opens mid-layer; the engine numbers the first full layer accordingly - GLM prefill: 77 cut, first = layer 2)
- the kind pattern matches the config (GLM: 1-3 dense_index, then shared x3, index every 4th from 7)
- each kind has a stable kernel count across layers of that kind
- no `UNCLASSIFIED` kernels and no `WARNING expected module ... missing`
- `averaged over k/n steps` - k < n means some steps had a different kernel sequence (often layer 1 or graph variants); fine if k is most of n

### 5. Sanity checks before delivering

- `kernel_dur_sum` vs `gpu_annotation_wall` in `step_summary`: equal within ~1% for single-stream ATOM; larger sum = overlapping streams (SGLang decode side stream) - say so
- layer totals × layer counts + prologue + epilogue ≈ kernel_dur_sum
- prefill and decode both present if both were requested; MTP draft spans are not inside the verify step
- state in the report: rank, exact markers (from `selected_steps`), number of averaged steps, skip rule / representative layers, that times are summed GPU `dur`

## Annotation fields (needed to interpret batch / context)

| framework | annotation | fields |
|---|---|---|
| ATOM prefill | `prefill[bs tok ctx sqsq sqsk sk]` | `tok` = new tokens; `ctx`/`sk` = KV length **after** this chunk (cached + new), so previous context = `ctx - tok` (= log `done:`); `sqsq = Σ tok_i²`, `sqsk = Σ tok_i·ctx_i`; bs>1 gives `ctx=[a, b]` |
| ATOM decode | `decode[bs=B/G tok d spec sqsq sqsk sk]` | B real seqs / G graph size; `tok = B·(spec+1)` verify rows; `sk = Σ seq KV length` -> per-request context = `sk/B`; `sqsk = (spec+1)·sk` |
| ATOM MTP draft | `propose_eagle[i/K ...]` | separate spans, not part of `decode[...]` |
| SGLang prefill | `step[EXTEND bs toks c_sq c_sqsq c_sqsk c_sk]` | `c_sk` = prefix + extend; also `step[MIXED ... c_* g_*]`, `step[IDLE bs=0]` |
| SGLang decode | `step[TARGET_VERIFY bs=N]`, `step[DECODE ...]` | no context fields; get context from aiperf / server metrics |

Regex trap: `sk=` is a suffix of `sqsk=`; always match `\bsk=`.

Detailed annotation fields only exist with `ATOM_ENABLE_DETAILED_ANNOTATION=1` (ATOM) or the
SGLang detailed-annotation option; capture with `ATOM_PROFILER_MORE=0` (no shapes / stacks)
unless shapes are needed for TFLOPS.

## Going beyond the breakdown (when asked)

- **Full-step / full-run split**: `step_summary` gives one step. For a whole benchmark, fit step time vs annotation fields on all trace steps (prefill: `a + b·tok + c·sqsk + d·sqsq`; decode verify: `a + b·bs + c·sk`), then apply to the run's step population (ATOM log `Scheduled prefill batch ... done: [..], new: [..]`, server-metrics decode timeslices). Check the modelled total against the window length.
- **Projection to another parallel layout**: multiply each module by a per-rank work factor (heads per rank, owned KV, intermediate per rank, link count). Verify collectives with a micro-benchmark: aiter QuickReduce INT4 all-reduce at 16384×6144 bf16 was 620 µs TP8 vs 685 µs TP4 (1.10×), not the 2× a link-count model predicts.
- **Cross-framework comparison**: compare per-layer group totals (attention projections, indexer, MLA, attention comm, MoE compute, MoE comm). Decode layers are comparable when the global batch matches; prefill steps under DPA+EP include lockstep waiting and are not per-token comparable.
