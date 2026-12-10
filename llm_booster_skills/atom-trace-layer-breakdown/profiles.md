# Writing a profile for a new model / framework

A profile is a plain Python module in `scripts/profiles/`. Pass its name (or a path) with
`--profile`. Start from the closest existing one:

| starting point | when |
|---|---|
| `glm52_atom.py` | ATOM, MLA / sparse MLA, TP or TP+DCP, layer has an obvious "first kernel" pattern |
| `glm52_sglang_dpa.py` | SGLang, DP-attention + EP, PD-disaggregated node traces, nested step spans |
| `minimax_m3_atom.py` | layer boundary needs custom logic (cut on attention core, walk back) |
| `minimax_m31_atom.py` | a variant of an existing profile: load it and change only what differs (here the layer kinds) |

## Fields

| field | required | meaning |
|---|---|---|
| `NUM_LAYERS` | yes | decoder layers in the target model (MTP/draft layers excluded) |
| `LAYER_BASE` | no (1) | number of the first model layer (`1` for GLM report convention, `0` for M3) |
| `PHASES` | yes | `{"prefill": regex, "decode": regex}` on `gpu_user_annotation` names |
| `GROUP_STRIP` | no | regex removed from a marker to get its shape key (default strips from ` sqsq=` to the end) |
| `LAYER_ANCHOR` | yes* | regex (or `{phase: regex}`) of a kernel that occurs exactly once per layer |
| `ANCHOR_SHIFT` | no (0) | layer start = anchor index + shift (GLM: -1, the GEMM before `fused_qk_rmsnorm`) |
| `WALK_BACK` | no | extend the start backwards while the previous kernel matches (input norm / quant) |
| `layer_starts(ks, phase)` | yes* | alternative to the three fields above: return the start index of every layer |
| `LAST_LAYER_END` | no | last layer ends at the last kernel matching this (its final collective); the rest is epilogue |
| `KINDS` | yes | ordered `[(kind, regex_or_callable)]`; regex = "any kernel in the layer matches"; callable gets the list of names |
| `DEFAULT_KIND` | yes | kind when nothing in `KINDS` matches |
| `REPRESENTATIVE` | no | `{kind: "first" \| "last" \| layer_number}`; `first` honours `SKIP_LAYERS` |
| `SKIP_LAYERS` | no (0) | leading layers not used as representatives (GLM: 6 = dense + IndexShare prefix) |
| `KIND_ORDER` | no | output order of kinds |
| `MILESTONES` | no | `{name: regex}` or `{name: (regex, [conditions])}`; counter += 1 **after** each matching kernel is classified |
| `RULES` | yes | ordered list of dicts, first match wins (see below) |
| `EXPECT` | no | `{kind: [modules]}` that must appear; missing ones are printed as warnings |
| `NORMALIZE` | no | extra `(regex, replacement)` kernel-name rules tried before the defaults |

\* either `LAYER_ANCHOR` (+ optional shift / walk-back) or `layer_starts`.

### Rules

```python
dict(module="attn_mla_core", match=r"mla_a8w8|mla_decode",   # regex on the raw kernel name
     when=["rope", "!a2a_pack", "tpar>=1"],                   # milestone conditions (all must hold)
     kinds=["index", "shared_index"],                          # optional: only in these layer kinds
     phase="decode",                                           # optional: only in this phase
     exclude=r"reduce")                                        # optional: regex that vetoes the match
```

Conditions: `name` (count ≥ 1), `!name` (count == 0), `name>=N`, `name<N`, `name==N`.
A milestone with conditions only counts when they hold, e.g. GEMMs after the attention core:
`"pf_gemm": (r"nvjet|TgvGemm", ["fmha"])`.

Classify by **position**, not name alone. Generic names (`kernel_gemm_0`, `nvjet_*`,
`copy_`, `fill_`, `ncclDevKernel_Generic_1`, `elementwise`) appear in several modules; use
milestones such as "first GEMM", "after the indexer", "after the first TP collective",
"between a2a pack and unpack".

## Recipe for a new model

1. `--list-markers`, then run with a minimal profile (anchor + one catch-all rule
   `dict(module="misc", match=".")`) and `--signatures 20`. Iterate until the layer count is
   right and kernel counts are stable per kind.
2. Dump one layer of each kind (`kernel_breakdown.csv` with everything `misc`) and read the
   kernel order. Read the serving source for the attention / MoE / communication path so each
   kernel gets the right module.
3. Add `KINDS` from what distinguishes layers (indexer kernels, MoE GEMMs, full vs sliding
   attention, linear-attention kernels...). Confirm against the config's layer-type list.
4. Write `MILESTONES` for the layer's structural landmarks, then `RULES` from the top of the
   layer down; put the most specific rules first and end each region with a catch-all.
5. Add `EXPECT` per kind so future traces that change kernel names fail loudly.
6. If a hand-made reference exists, diff module labels kernel by kernel (all three shipped
   profiles were checked this way).

## Module naming conventions

Keep names comparable across profiles so cross-framework tables line up:
`attn_input_norm*`, `attn_qkv_a_proj`, `attn_q_b_proj`, `attn_qk_norm*`, `indexer_*`,
`attn_rope*`, `attn_mla_metadata`, `attn_mla_core`, `attn_mla_reduce`,
`attn_q_absorb_bmm(W_UK)`, `attn_v_up_bmm(W_UV)`, `attn_out_proj`, `dcp_*`,
`tp_allreduce_attn`, `tp_allreduce_moe` / `tp_allreduce_mlp`, `post_attn_norm`,
`moe_router_gemm`, `moe_topk`, `moe_sort_quant`, `moe_gemm1(gate_up)`, `moe_gemm2(down)`,
`moe_reduce`, `shared_expert`, `moe_*_comm`, `mlp_*` (dense layers), `*_misc` (catch-alls).
