---
name: e2e-optimization
description: Entry point for end-to-end inference optimization on AMD GPUs. Routes to the sub-skill that fits the task; today that is amd-e2e-lowering, which derives operator fusion boundaries (C0-C4 cost classes plus a communication axis) from e2e measurements and gates them against AMD hard limits (gfx942 / gfx950 / gfx1250). Use when planning how to lower or fuse an end-to-end workload on MI300 / MI355X / MI450, deciding where to cut or fuse kernel boundaries, or reviewing a fusion proposal. It produces a plan and runs nothing; for layer or kernel breakdowns from traces use atom-trace-layer-breakdown, for benchmarks use llm-benchmark-workflow, for profiling use llm-profile-workflow.
---

# E2E optimization

> **INTERNAL-ONLY.** `amd-e2e-lowering` is synthesized from internal and external sources and is marked not for public release by its authors.
> See [amd-e2e-lowering/PROVENANCE.md](amd-e2e-lowering/PROVENANCE.md) for sources and the evidence boundary.

## Sub-skills

| Sub-skill | Use when | Entry |
|---|---|---|
| `amd-e2e-lowering` | Turning e2e measurements (TPS@SLA or TPM/chip) into a fusion / lowering plan: which boundaries to cut, which to fuse, and what must be verified. | [amd-e2e-lowering/SKILL.md](amd-e2e-lowering/SKILL.md) |

## Status of `amd-e2e-lowering`

- It is a **proposal under review**, not an admitted agent component. Its own PROVENANCE says it has never run on a GPU: no measurement, compile, PMC or A/B.
- All 28 fusion recipes are structural evidence only. Do not quote them as speedups.
- It refuses to give a plan without a confirmed gfx target, an in-engine measurement path, real data, and a known communication topology.
- `scripts/boundary_budget.py` is an arithmetic screen, not a proof. Check it with `python amd-e2e-lowering/scripts/boundary_budget.py --self-test` (20 cases).

## Related skills in this repo

- `atom-trace-layer-breakdown`: per-layer kernel breakdown from profiler traces. Feeds Step 1 (attribution) of `amd-e2e-lowering`.
- `llm-profile-workflow`, `llm-benchmark-workflow`: collect the real-engine profile and benchmark numbers the plan must be built on.
- `review/atom-performance-review`: review a performance PR that claims a fusion win.
