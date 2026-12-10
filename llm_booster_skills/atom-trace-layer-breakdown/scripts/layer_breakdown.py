#!/usr/bin/env python3
"""Decoder-layer GPU kernel breakdown from a torch-profiler Chrome trace.

Model / framework knowledge lives in a profile module (profiles/*.py); this file is
model-agnostic. See ../SKILL.md for the workflow and ../profiles.md for the profile
format.

Typical use:
  # 1. what step annotations does the trace have?
  python layer_breakdown.py --profile glm52_atom --trace rank_0/x.pt.trace.json.gz --list-markers
  # 2. breakdown (auto-select prefill = largest tok, decode = largest recurring bs)
  python layer_breakdown.py --profile glm52_atom --trace rank_0/x.pt.trace.json.gz --out out/glm52_c48
  # 3. pin exact markers (full string = one step; prefix = all steps with that prefix)
  python layer_breakdown.py --profile glm52_atom --trace ... --out ... \
      --prefill 'prefill[bs=1 tok=16384 ctx=164864 sqsq=268435456 sqsk=2701131776 sk=164864]' \
      --decode 'decode[bs=26/28 tok=104 d=26 spec=3'
"""
import argparse
import bisect
import csv
import gzip
import importlib.util
import json
import os
import pickle
import re
import statistics
import sys
from collections import OrderedDict, defaultdict

GPU_CATS = ("kernel", "gpu_memcpy", "gpu_memset")
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- loading

def load_events(path, cache_dir=None):
    """Kernel + gpu_user_annotation events. Accepts .json(.gz) traces or a .pkl list of events."""
    if path.endswith(".pkl"):
        ev = pickle.load(open(path, "rb"))
        return [e for e in ev if e.get("cat") in GPU_CATS + ("gpu_user_annotation",)]
    cache = os.path.join(cache_dir or os.path.dirname(os.path.abspath(path)),
                         os.path.basename(path) + ".bdcache.pkl")
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return pickle.load(open(cache, "rb"))
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        raw = json.load(f)["traceEvents"]
    ev = [{"name": e["name"], "cat": e["cat"], "ts": e["ts"], "dur": e["dur"]}
          for e in raw if e.get("ph") == "X" and e.get("cat") in GPU_CATS + ("gpu_user_annotation",)]
    try:
        pickle.dump(ev, open(cache, "wb"))
    except OSError:
        pass
    return ev


class Trace:
    def __init__(self, events):
        self.ann = sorted([e for e in events if e["cat"] == "gpu_user_annotation"], key=lambda e: e["ts"])
        self.k = sorted([e for e in events if e["cat"] in GPU_CATS], key=lambda e: e["ts"])
        self.ts = [e["ts"] for e in self.k]

    def window(self, a):
        return self.k[bisect.bisect_left(self.ts, a["ts"]):bisect.bisect_right(self.ts, a["ts"] + a["dur"])]

    def steps(self, phase_re):
        """Outer (longest) GPU annotation of each nested group whose name matches phase_re.

        Frameworks often emit the same step name 2-3x nested (SGLang outer/inner); only
        the outer span covers every kernel of the step.
        """
        xs = [e for e in self.ann if re.search(phase_re, e["name"])]
        out = []
        for e in xs:
            if out and e["name"] == out[-1]["name"] and e["ts"] < out[-1]["ts"] + out[-1]["dur"]:
                if e["dur"] > out[-1]["dur"]:
                    out[-1] = e
                continue
            out.append(e)
        return out

# ---------------------------------------------------------------- profile helpers

def load_profile(name):
    path = name if name.endswith(".py") else os.path.join(HERE, "profiles", name + ".py")
    spec = importlib.util.spec_from_file_location("bd_profile", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def per_phase(v, phase):
    return v.get(phase, v.get("*")) if isinstance(v, dict) else v


def group_key(P, marker):
    """Marker with per-step-varying fields (context sums) removed; used to group steps."""
    rx = getattr(P, "GROUP_STRIP", r"\s+(sqsq|c_sqsq|g_sqsq)=.*$")
    k = re.sub(rx, "", marker)
    return k if k.endswith("]") else k + "]"


def num(marker, field):
    m = re.search(r"\b%s=(\d+)" % field, marker)
    return int(m.group(1)) if m else -1


def cond_ok(c, cnt):
    m = re.fullmatch(r"(!)?(\w+)(?:(>=|<=|==|<|>)(\d+))?", c.replace(" ", ""))
    if not m:
        raise ValueError(f"bad condition {c!r}")
    neg, f, op, n = m.groups()
    v = cnt.get(f, 0)
    if neg:
        return v == 0
    if not op:
        return v >= 1
    n = int(n)
    return {">=": v >= n, "<=": v <= n, "==": v == n, "<": v < n, ">": v > n}[op]


CLEAN = [(r"^void ", ""), (r"\.kd$", ""), (r"^\(anonymous namespace\)::", "")]

# first match wins; the whole name is replaced by re.sub(pattern, repl)
DEFAULT_NORMALIZE = [
    (r"^_ZN5aiter\d+dynamic_per_token_scaled_quant_kernelIDF16bDB8_Li(\d+)E.*", r"aiter::dynamic_per_token_scaled_quant<\1>"),
    (r"^_ZN5aiter\d+fused_qk_rmsnorm_group_quant_kernelIDF16bDB8_Li(\d+)ELi(\d+)E.*", r"aiter::fused_qk_rmsnorm_group_quant<\1,\2>"),
    (r"^.*aiter::allreduce_prototype_twoshot<.*CodecQ(\d).*", r"aiter::allreduce_prototype_twoshot(q\1)"),
    (r"^.*FillFunctor<([^>]+)>.*", r"fill_<\1>"),
    (r"^.*vectorized_gather_kernel.*", "index_select(gather)"),
    (r"^.*index_put_kernel_impl.*", "index_put"),
    (r"^.*gpu_index_kernel.*", "index"),
    (r"^.*float8_copy.*", "copy_fp8"),
    (r"^.*direct_copy_kernel.*", "copy_"),
    (r"^.*_scatter_gather_elementwise_kernel.*", "scatter_gather"),
    (r"^(ncclDevKernel_\w+|mscclKernel_\w+)\(.*", r"\1"),
    (r"^_ZN5aiter\d+([A-Za-z_0-9]+?)(?:I[A-Z]|E[A-Z]|Ev|EE).*", r"aiter::\1"),
]


def make_normalizer(P):
    clean = [(re.compile(x), y) for x, y in CLEAN]
    rules = [(re.compile(x), y) for x, y in list(getattr(P, "NORMALIZE", [])) + DEFAULT_NORMALIZE]
    maxlen = getattr(P, "NAME_MAXLEN", 100)

    def norm(n):
        for rx, rep in clean:
            n = rx.sub(rep, n)
        for rx, rep in rules:
            if rx.search(n):
                return rx.sub(rep, n)[:maxlen]
        n = n.split("(")[0] if "(" in n else n          # drop argument list
        n = n.split("<")[0] if "<" in n else n          # drop template args of unmatched names
        return n[:maxlen]
    return norm

# ---------------------------------------------------------------- layer cutting & classification

def layer_bounds(P, ks, phase):
    """[(start, end)] per decoder layer inside one step window."""
    if hasattr(P, "layer_starts"):
        starts = P.layer_starts(ks, phase)
    else:
        rx = re.compile(per_phase(P.LAYER_ANCHOR, phase))
        shift = per_phase(getattr(P, "ANCHOR_SHIFT", 0), phase) or 0
        back = per_phase(getattr(P, "WALK_BACK", None), phase)
        back = re.compile(back) if back else None
        starts = []
        for i, k in enumerate(ks):
            if rx.search(k["name"]):
                s = i + shift
                while back and s > 0 and back.search(ks[s - 1]["name"]):
                    s -= 1
                if not starts or s > starts[-1]:
                    starts.append(s)
    bounds = [(s, starts[j + 1] if j + 1 < len(starts) else len(ks)) for j, s in enumerate(starts)]
    end_rx = per_phase(getattr(P, "LAST_LAYER_END", None), phase)
    if bounds and end_rx:
        s, e = bounds[-1]
        hits = [i for i in range(s, e) if re.search(end_rx, ks[i]["name"])]
        if hits:
            bounds[-1] = (s, hits[-1] + 1)
    return bounds


def layer_kind(P, names):
    for kind, pred in P.KINDS:
        if (pred(names) if callable(pred) else any(re.search(pred, n) for n in names)):
            return kind
    return P.DEFAULT_KIND


def classify(P, phase, kind, seg):
    rules = [r for r in P.RULES if (r.get("phase") in (None, phase)) and (not r.get("kinds") or kind in r["kinds"])]
    for r in rules:
        r.setdefault("_rx", re.compile(r["match"]))
        if r.get("exclude"):
            r.setdefault("_ex", re.compile(r["exclude"]))
    ms = []
    for name, spec in getattr(P, "MILESTONES", {}).items():
        rx, conds = (spec, []) if isinstance(spec, str) else spec
        ms.append((name, re.compile(rx), conds))
    cnt = defaultdict(int)
    out = []
    for k in seg:
        n = k["name"]
        mod = "misc"
        for r in rules:
            if r["_rx"].search(n) and not (r.get("_ex") and r["_ex"].search(n)) \
                    and all(cond_ok(c, cnt) for c in r.get("when", [])):
                mod = r["module"]
                break
        out.append(mod)
        upd = [name for name, rx, conds in ms if rx.search(n) and all(cond_ok(c, cnt) for c in conds)]
        for name in upd:
            cnt[name] += 1
    return out


def step_layers(P, ks, phase):
    """{model_layer: (kind, kernels)} plus prologue / epilogue kernels."""
    b = layer_bounds(P, ks, phase)
    nl = P.NUM_LAYERS
    base = getattr(P, "LAYER_BASE", 1)
    if len(b) > nl:
        b = b[:nl]
    first = base + (nl - len(b))          # window opened mid-layer -> first full layer is later
    layers = OrderedDict()
    for j, (s, e) in enumerate(b):
        seg = ks[s:e]
        layers[first + j] = (layer_kind(P, [x["name"] for x in seg]), seg)
    pro = ks[:b[0][0]] if b else ks
    epi = ks[b[-1][1]:] if b else []
    return layers, pro, epi, first


def representatives(P, layers, phase, override=None):
    base = getattr(P, "LAYER_BASE", 1)
    if override:
        return [(L, layers[L][0]) for L in override if L in layers]
    skip = getattr(P, "SKIP_LAYERS", 0)
    pick = getattr(P, "REPRESENTATIVE", {})
    by_kind = defaultdict(list)
    for L, (kd, _) in layers.items():
        by_kind[kd].append(L)
    out = []
    for kd, Ls in by_kind.items():
        how = pick.get(kd, "first")
        if isinstance(how, int):
            L = how if how in Ls else Ls[0]
        elif how == "last":
            L = Ls[-1]
        else:
            cand = [x for x in Ls if x >= base + skip]
            L = (cand or Ls)[0]
        out.append((L, kd))
    order = getattr(P, "KIND_ORDER", None)
    return sorted(out, key=lambda x: (order.index(x[1]) if order and x[1] in order else 99, x[0]))

# ---------------------------------------------------------------- step selection

def select_steps(P, tr, phase, sel, how, min_occ):
    steps = tr.steps(per_phase(P.PHASES, phase))
    if not steps:
        return []
    if sel:
        m = [e for e in steps if e["name"] == sel] or [e for e in steps if e["name"].startswith(sel)]
        if not m:
            raise SystemExit(f"[{phase}] no step annotation equals or starts with {sel!r}; use --list-markers")
    elif phase == "decode":
        groups = defaultdict(list)
        for e in steps:
            groups[group_key(P, e["name"])].append(e)
        cand = [g for g, v in groups.items() if len(v) >= min_occ] or list(groups)
        g = max(cand, key=lambda g: (num(g, "bs"), len(groups[g])))
        m = groups[g]
    else:
        tok = lambda e: max(num(e["name"], "tok"), num(e["name"], "toks"))
        mx = max(tok(e) for e in steps)
        m = [e for e in steps if tok(e) == mx]
    m = sorted(m, key=lambda e: e["dur"])
    if how == "median":
        return [m[len(m) // 2]]
    if how == "max":
        return [m[-1]]
    return m

# ---------------------------------------------------------------- main

def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True, help="profile name in profiles/ or path to a .py")
    ap.add_argument("--trace", help="trace .json.gz / .pkl containing both phases")
    ap.add_argument("--prefill-trace", help="trace for prefill (e.g. PD prefill node)")
    ap.add_argument("--decode-trace", help="trace for decode (e.g. PD decode node)")
    ap.add_argument("--out", help="output prefix, e.g. out/glm52_c48")
    ap.add_argument("--prefill", help="full marker (one step) or prefix (all matching steps)")
    ap.add_argument("--decode", help="full marker (one step) or prefix (all matching steps)")
    ap.add_argument("--prefill-steps", default="median", choices=("median", "max", "all"))
    ap.add_argument("--decode-steps", default="all", choices=("median", "max", "all"))
    ap.add_argument("--min-occ", type=int, default=5, help="decode auto-select: min occurrences of a shape")
    ap.add_argument("--layers", help="report these model layers instead of one per kind, e.g. 7,8")
    ap.add_argument("--phases", default="prefill,decode")
    ap.add_argument("--list-markers", action="store_true")
    ap.add_argument("--signatures", type=int, default=12, help="print first N layer signatures for checking")
    a = ap.parse_args()

    P = load_profile(a.profile)
    norm = make_normalizer(P)
    traces = {}
    for ph in a.phases.split(","):
        path = getattr(a, f"{ph}_trace") or a.trace
        if path:
            traces[ph] = traces.get(path) or Trace(load_events(path))
            traces[path] = traces[ph]

    census = []
    for ph in a.phases.split(","):
        if ph not in traces:
            continue
        groups = defaultdict(list)
        for e in traces[ph].steps(per_phase(P.PHASES, ph)):
            groups[group_key(P, e["name"])].append(e)
        for g, v in sorted(groups.items(), key=lambda x: -sum(e["dur"] for e in x[1])):
            d = sorted(e["dur"] for e in v)
            census.append(dict(phase=ph, shape_key=g, count=len(v), dur_p50_us=round(d[len(d) // 2], 1),
                               dur_total_us=round(sum(d), 1), example_full_marker=v[len(v) // 2]["name"]))
    if a.list_markers or not a.out:
        for c in census[:60]:
            print(f"{c['phase']:7s} x{c['count']:<5d} p50 {c['dur_p50_us']/1e3:9.2f}ms  {c['shape_key']}")
        if not a.out:
            return
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    override = [int(x) for x in a.layers.split(",")] if a.layers else None

    kern, mods, lsum, ssum, sel_rows = [], [], [], [], []
    for ph in a.phases.split(","):
        if ph not in traces:
            continue
        tr = traces[ph]
        steps = select_steps(P, tr, ph, getattr(a, ph), getattr(a, f"{ph}_steps"), a.min_occ)
        if not steps:
            print(f"[{ph}] no steps"); continue
        parsed = []
        for e in steps:
            layers, pro, epi, first = step_layers(P, tr.window(e), ph)
            parsed.append((e, layers, pro, epi, first))
        rep_i = sorted(range(len(parsed)), key=lambda i: parsed[i][0]["dur"])[len(parsed) // 2]
        rep_e, rep_layers, rep_pro, rep_epi, rep_first = parsed[rep_i]
        marker = rep_e["name"]
        for i, (e, layers, *_r) in enumerate(parsed):
            sel_rows.append(dict(phase=ph, full_marker=e["name"], gpu_annotation_us=round(e["dur"], 2),
                                 kernels=len(tr.window(e)), layers_found=len(layers),
                                 role="representative" if i == rep_i else "averaged"))
        if len(rep_layers) < P.NUM_LAYERS - 3:
            print(f"WARNING [{ph}] only {len(rep_layers)} layers cut (expected ~{P.NUM_LAYERS}); check LAYER_ANCHOR")

        # layer signatures for eyeballing the cut / kind assignment
        print(f"\n[{ph}] {marker}  (x{len(steps)} steps, rep GPU {rep_e['dur']/1e3:.2f} ms, layers {len(rep_layers)}, first layer {rep_first})")
        for L, (kd, seg) in list(rep_layers.items())[:a.signatures]:
            print(f"   L{L:<3d} {kd:16s} {len(seg):4d} kernels {sum(x['dur'] for x in seg):10.1f} us")

        reps = representatives(P, rep_layers, ph, override)
        for L, kd in reps:
            ref = [x["name"] for x in rep_layers[L][1]]
            segs = [lay[L][1] for _, lay, *_r in parsed if L in lay and [x["name"] for x in lay[L][1]] == ref]
            avg = [dict(name=ref[i], dur=statistics.mean(s[i]["dur"] for s in segs),
                        dmin=min(s[i]["dur"] for s in segs), dmax=max(s[i]["dur"] for s in segs))
                   for i in range(len(ref))]
            cls = classify(P, ph, kd, avg)
            tot = sum(x["dur"] for x in avg)
            agg = OrderedDict()
            for o, (x, m) in enumerate(zip(avg, cls), 1):
                kern.append(dict(phase=ph, marker=marker, n_steps=len(segs), layer_kind=kd, model_layer=L,
                                 kernel_order=o, module=m, kernel_name=norm(x["name"]),
                                 kernel_time_us=round(x["dur"], 2), min_us=round(x["dmin"], 2), max_us=round(x["dmax"], 2)))
                g = agg.setdefault(m, [0.0, 0]); g[0] += x["dur"]; g[1] += 1
            for m, (t, c) in agg.items():
                mods.append(dict(phase=ph, marker=marker, layer_kind=kd, model_layer=L, module=m, kernels=c,
                                 time_us=round(t, 2), pct_of_layer=round(100 * t / tot, 2)))
            unk = [norm(x["name"]) for x, m in zip(avg, cls) if m in ("misc",)]
            print(f"   -> L{L} [{kd}] {len(avg)} kernels, {tot:.1f} us, averaged over {len(segs)}/{len(parsed)} steps"
                  + (f"; UNCLASSIFIED: {unk}" if unk else ""))
            for need in getattr(P, "EXPECT", {}).get(kd, []):
                if need not in agg:
                    print(f"      WARNING expected module {need!r} missing in L{L} [{kd}]")

        # whole representative step
        ksum = sum(x["dur"] for x in tr.window(rep_e))
        step_mod, step_kind = defaultdict(float), defaultdict(lambda: [0, 0.0])
        for L, (kd, seg) in rep_layers.items():
            t = sum(x["dur"] for x in seg)
            lsum.append(dict(phase=ph, marker=marker, model_layer=L, layer_kind=kd, kernels=len(seg),
                             time_us=round(t, 2), pct_of_step=round(100 * t / ksum, 2)))
            step_kind[kd][0] += 1; step_kind[kd][1] += t
            for x, m in zip(seg, classify(P, ph, kd, seg)):
                step_mod[m] += x["dur"]
        row = lambda scope, item, n, t: dict(phase=ph, marker=marker, scope=scope, item=item, count=n,
                                             time_us=round(t, 2), pct_of_kernel_sum=round(100 * t / ksum, 2))
        for kd, (n, t) in step_kind.items():
            ssum.append(row("layer_kind", kd, n, t))
        for m, t in sorted(step_mod.items(), key=lambda x: -x[1]):
            ssum.append(row("module_all_layers", m, "", t))
        ssum.append(row("outside_layers", "prologue", len(rep_pro), sum(x["dur"] for x in rep_pro)))
        ssum.append(row("outside_layers", "epilogue", len(rep_epi), sum(x["dur"] for x in rep_epi)))
        ssum.append(row("total", "kernel_dur_sum", len(tr.window(rep_e)), ksum))
        ssum.append(row("total", "gpu_annotation_wall", 1, rep_e["dur"]))

    p = a.out
    write_csv(p + "_kernel_breakdown.csv", kern)
    write_csv(p + "_module_summary.csv", mods)
    write_csv(p + "_layer_summary.csv", lsum)
    write_csv(p + "_step_summary.csv", ssum)
    write_csv(p + "_selected_steps.csv", sel_rows)
    write_csv(p + "_markers.csv", census)
    print(f"\nwrote {p}_{{kernel_breakdown,module_summary,layer_summary,step_summary,selected_steps,markers}}.csv")


if __name__ == "__main__":
    main()
