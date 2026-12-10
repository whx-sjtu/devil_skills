#!/usr/bin/env python3
"""aiperf sweep results -> the series JSON the plot scripts read.

Walks a sweep root, finds every `aiperf_artifacts/profile_export_aiperf.json`,
and emits one point per concurrency:

    {"conc": 12, "p90_intvty": 39.7, "p90_e2e_norm": 18.2, "tput_per_chip": 5474.0}

The three metric definitions are chosen to match what the InferenceX API reports
for the reference series, so our points and theirs land on the same axes:

  p90_intvty            1000 / p90(inter_token_latency_ms)   decode only, no TTFT
  p90_e2e_norm          1 / p90(request_latency_s / output_tokens)  includes TTFT
  tput_per_chip         effective_total_throughput / --gpus  input + output tokens
  output_tput_per_chip  output_token_throughput / --gpus     generated tokens only
  p90_ttft_ms           p90(time_to_first_token), ms
  p90_e2el_s            p90(request_latency), seconds

p90_e2e_norm has to be recomputed from the per-request JSONL: it is a percentile
OF A RATIO, so it cannot be recovered from the aggregated export (p90 of e2el
divided by p90 of osl is a different number). Cancelled and warmup requests are
excluded, matching the aggregate export.

The percentile / ratio logic matches the sweep-reporting tooling these numbers
were originally published with, so a series produced here lines up with rows
recorded from the same runs.

Usage:
    aiperf_to_series.py --root results/my-sweep --gpus 8 --out our_series.json
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path


def percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * p / 100.0
    f, c = math.floor(k), math.ceil(k)
    if f == c:
        return values[int(k)]
    return values[f] * (c - k) + values[c] * (k - f)


def stat(data, name, key="avg"):
    item = data.get(name) or {}
    value = item.get(key)
    return float(value) if value is not None else None


def to_seconds(value, unit):
    """aiperf reports latency in ms in current exports, sec in older ones."""
    if value is None:
        return None
    if unit in ("ms", "milliseconds"):
        return value / 1000.0
    if unit in ("us", "microseconds"):
        return value / 1e6
    return value  # sec


def find_conc(data, case_dir):
    """Concurrency from the run's own config, falling back to the dir name."""
    blob = json.dumps(data.get("input_config", {}))
    m = re.search(r'"concurrency"\s*:\s*(\d+)', blob)
    if m:
        return int(m.group(1))
    m = re.match(r"c(\d+)", case_dir.name)
    return int(m.group(1)) if m else None


def e2e_norm_intvty(jsonl_path):
    """1 / p90(latency / output tokens), the TTFT-inclusive interactivity."""
    if not jsonl_path.exists():
        return None
    ratios = []
    with jsonl_path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            meta = rec.get("metadata", {})
            if meta.get("benchmark_phase") != "profiling" or meta.get("was_cancelled"):
                continue
            metrics = rec.get("metrics", {})
            e2el = (metrics.get("request_latency") or {}).get("value")
            osl = (metrics.get("output_sequence_length") or {}).get("value")
            if e2el and osl and e2el > 0 and osl > 0:
                ratios.append((float(e2el) / 1000.0) / float(osl))
    p90 = percentile(ratios, 90)
    return (1.0 / p90) if p90 else None


def point_from_case(case_dir, gpus):
    art = case_dir / "aiperf_artifacts"
    export = art / "profile_export_aiperf.json"
    with export.open() as f:
        data = json.load(f)

    conc = find_conc(data, case_dir)
    if conc is None:
        print(
            f"  ! {case_dir.name}: no concurrency in input_config or dir name, skipped",
            file=sys.stderr,
        )
        return None

    total = stat(data, "effective_total_throughput")
    if total is None:
        inp, out = stat(data, "input_token_throughput"), stat(
            data, "output_token_throughput"
        )
        total = (inp + out) if (inp is not None and out is not None) else None

    itl_unit = (data.get("inter_token_latency") or {}).get("unit")
    itl_p90 = to_seconds(stat(data, "inter_token_latency", "p90"), itl_unit)
    ttft_unit = (data.get("time_to_first_token") or {}).get("unit")
    ttft_p90 = to_seconds(stat(data, "time_to_first_token", "p90"), ttft_unit)
    e2el_unit = (data.get("request_latency") or {}).get("unit")
    e2el_p90 = to_seconds(stat(data, "request_latency", "p90"), e2el_unit)
    output = stat(data, "output_token_throughput")

    # Everything a chart might want on either axis. Fields a chart does not name
    # are carried along and ignored, so one conversion serves every view.
    point = {
        "conc": conc,
        "p90_intvty": (1.0 / itl_p90) if itl_p90 else None,
        "p90_e2e_norm": e2e_norm_intvty(art / "profile_export.jsonl"),
        "tput_per_chip": (total / gpus) if total is not None else None,
        "output_tput_per_chip": (output / gpus) if output is not None else None,
        "p90_ttft_ms": (ttft_p90 * 1000.0) if ttft_p90 else None,
        "p90_e2el_s": e2el_p90,
    }
    errors = sum(item.get("count", 0) for item in data.get("error_summary", []))
    if errors:
        point["errors"] = int(errors)
    core = ("conc", "p90_intvty", "p90_e2e_norm", "tput_per_chip")
    missing = [k for k in core if point.get(k) is None]
    if missing:
        print(f"  ! {case_dir.name}: missing {', '.join(missing)}", file=sys.stderr)
    return point


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--root",
        required=True,
        help="sweep root (searched recursively) or a single case dir",
    )
    ap.add_argument(
        "--gpus",
        type=int,
        required=True,
        help="GPUs the server actually used -- divides total throughput",
    )
    ap.add_argument("--out", help="output JSON (default: stdout)")
    ap.add_argument("--label", help='optional "series" field written into each point')
    ap.add_argument("--max-depth", type=int, default=3)
    args = ap.parse_args()

    root = Path(args.root)
    if not root.exists():
        sys.exit(f"no such path: {root}")

    # Depth 0 lets --root point straight at one case dir; deeper levels walk a
    # sweep root whose layout (c8_lmcache_dcp8/, etc.) varies per campaign.
    exports = []
    for depth in range(args.max_depth + 1):
        pattern = "/".join(
            ["*"] * depth + ["aiperf_artifacts", "profile_export_aiperf.json"]
        )
        exports.extend(root.glob(pattern))
    cases = sorted({e.parent.parent for e in exports})
    if not cases:
        sys.exit(f"found no aiperf_artifacts/profile_export_aiperf.json under {root}")

    print(f"{len(cases)} case(s) under {root}", file=sys.stderr)
    points = []
    for case in cases:
        pt = point_from_case(case, args.gpus)
        if pt:
            if args.label:
                pt["series"] = args.label
            points.append(pt)

    points.sort(key=lambda p: p["conc"])
    blob = json.dumps(points, indent=1)
    if args.out:
        Path(args.out).write_text(blob + "\n")
        print(
            f"wrote {args.out}  ({len(points)} points: "
            f"conc {','.join(str(p['conc']) for p in points)})",
            file=sys.stderr,
        )
    else:
        print(blob)


if __name__ == "__main__":
    main()
