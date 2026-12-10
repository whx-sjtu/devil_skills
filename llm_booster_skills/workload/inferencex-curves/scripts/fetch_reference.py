#!/usr/bin/env python3
"""InferenceX public API -> reference series JSON, in the same shape our runs use.

Two calls, because one metric lives outside the benchmark record:

  GET /api/v1/benchmarks?model=<slug>        rows: id, hardware, framework,
                                             benchmark_type, conc, metrics{...}
  GET /api/v1/derived-agentic-metrics?ids=   p90_e2e_norm_intvty per result id

Field mapping (verified against the live API):
  conc            <- row["conc"]
  p90_intvty      <- row["metrics"]["p90_intvty"]      decode only, excludes TTFT
  tput_per_chip   <- row["metrics"]["tput_per_gpu"]    input + output tokens
  p90_e2e_norm    <- derived[id]["p90_e2e_norm_intvty"]  includes TTFT

Series are grouped by hardware+framework, so one call yields every reference
curve for a model. Raw responses are cached so a chart can be rebuilt offline and
so a later re-run can be diffed against what the site said at the time.

On a host without direct egress, export HTTPS_PROXY first; the script uses
whatever the environment already exports and names it in connection errors.

Usage:
    fetch_reference.py --model Kimi-K3 --out ref_series.json
    fetch_reference.py --model Kimi-K3 --list          # what series exist
"""

import argparse
import collections
import gzip
import io
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "https://inferencex.semianalysis.com"
DERIVED_BATCH = 200  # the endpoint's documented cap


def get_json(url, timeout=60):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "inferencex-curves/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
    except urllib.error.HTTPError as e:
        body = e.read()[:400].decode("utf-8", "replace")
        sys.exit(f"HTTP {e.code} for {url}\n{body}")
    except urllib.error.URLError as e:
        sys.exit(
            f"cannot reach {url}: {e.reason}\n"
            f"(HTTPS_PROXY={os.environ.get('HTTPS_PROXY', '<unset>')})"
        )
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        sys.exit(
            f"{url} did not return JSON. First 400 bytes:\n"
            f"{raw[:400].decode('utf-8', 'replace')}"
        )


def rows_of(blob):
    if isinstance(blob, list):
        return blob
    for key in ("results", "rows", "data", "benchmarks"):
        if isinstance(blob.get(key), list):
            return blob[key]
    sys.exit(f"unexpected response shape; top-level keys: {list(blob)[:10]}")


def fetch_derived(base, ids, cache_dir):
    """id -> p90_e2e_norm_intvty, batched at the endpoint's documented cap."""
    out = {}
    for i in range(0, len(ids), DERIVED_BATCH):
        chunk = ids[i : i + DERIVED_BATCH]
        url = f"{base}/api/v1/derived-agentic-metrics?ids={','.join(chunk)}"
        blob = get_json(url)
        if cache_dir:
            write_cache(cache_dir, f"derived_{i // DERIVED_BATCH}.json", blob)
        items = blob if isinstance(blob, dict) else {}
        for key in ("results", "data", "metrics"):
            if isinstance(items.get(key), (dict, list)):
                items = items[key]
                break
        if isinstance(items, list):
            items = {str(r.get("id")): r for r in items}
        for rid, rec in items.items():
            if isinstance(rec, dict):
                val = rec.get("p90_e2e_norm_intvty")
                if val:
                    out[str(rid)] = float(val)
    return out


def write_cache(cache_dir, name, blob):
    os.makedirs(cache_dir, exist_ok=True)
    with open(os.path.join(cache_dir, name), "w") as f:
        json.dump(blob, f, indent=1)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--model", required=True, help="API model slug, e.g. Kimi-K3, GLM-5"
    )
    ap.add_argument(
        "--benchmark-type",
        default="agentic_traces",
        help="agentic_traces (default), or '' to keep every type",
    )
    ap.add_argument(
        "--hardware",
        action="append",
        default=[],
        help="keep only these (repeatable), e.g. --hardware mi355x",
    )
    ap.add_argument(
        "--framework",
        action="append",
        default=[],
        help="keep only these (repeatable), e.g. --framework vllm",
    )
    ap.add_argument(
        "--isl", type=int, help="input length filter (single_turn benchmarks)"
    )
    ap.add_argument(
        "--osl", type=int, help="output length filter (single_turn benchmarks)"
    )
    ap.add_argument("--date", help="as-of snapshot, YYYY-MM-DD")
    ap.add_argument("--exact-date", action="store_true", help="require that exact date")
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--cache-dir", help="save raw API responses here")
    ap.add_argument("--out", help="output JSON (default: stdout)")
    ap.add_argument(
        "--list",
        action="store_true",
        help="print the available hardware/framework series and exit",
    )
    ap.add_argument(
        "--no-derived",
        action="store_true",
        help="skip the second call; p90_e2e_norm will be absent",
    )
    args = ap.parse_args()

    url = f"{args.base_url}/api/v1/benchmarks?model={args.model}"
    if args.date:
        url += f"&date={args.date}"
        if args.exact_date:
            url += "&exact=true"
    blob = get_json(url)
    if args.cache_dir:
        write_cache(args.cache_dir, "benchmarks.json", blob)
    rows = rows_of(blob)

    if args.benchmark_type:
        rows = [r for r in rows if r.get("benchmark_type") == args.benchmark_type]
    if args.hardware:
        rows = [r for r in rows if r.get("hardware") in args.hardware]
    if args.framework:
        rows = [r for r in rows if r.get("framework") in args.framework]
    if args.isl is not None:
        rows = [r for r in rows if r.get("isl") == args.isl]
    if args.osl is not None:
        rows = [r for r in rows if r.get("osl") == args.osl]
    if not rows:
        sys.exit("no rows left after filtering; re-run with --list to see what exists")

    if args.list:
        counts = collections.Counter(
            (r.get("hardware"), r.get("framework")) for r in rows
        )
        print(
            f"{len(rows)} rows for {args.model} "
            f"(benchmark_type={args.benchmark_type or 'any'})"
        )
        for (hw, fw), n in sorted(counts.items()):
            group = [
                r for r in rows if r.get("hardware") == hw and r.get("framework") == fw
            ]
            concs = sorted({r.get("conc") for r in group})
            # single_turn rows carry real isl/osl; agentic rows leave them null
            shapes = sorted(
                {(r.get("isl"), r.get("osl")) for r in group if r.get("isl")}
            )
            shape_note = f"   isl/osl {shapes}" if shapes else ""
            print(f"  {hw + chr(95) + fw:<22} {n:>3} rows   conc {concs}{shape_note}")
        return

    derived = {}
    if not args.no_derived:
        ids = [str(r["id"]) for r in rows if r.get("id") is not None]
        derived = fetch_derived(args.base_url, ids, args.cache_dir)
        print(
            f"derived metrics: {len(derived)}/{len(ids)} ids returned p90_e2e_norm_intvty",
            file=sys.stderr,
        )

    # A fixed-ISL model carries several (isl, osl) shapes under one
    # hardware+framework, and merging them into one curve would draw a line
    # through three different workloads. Split them unless the caller pinned a
    # shape. Agentic rows have isl/osl null, so this is a no-op there.
    shapes = {(r.get("isl"), r.get("osl")) for r in rows}
    split_shapes = len(shapes) > 1
    if split_shapes:
        print(
            f"! {len(shapes)} different (isl, osl) shapes in these rows; keying series by "
            f"shape as well. Pin one with --isl/--osl for a single curve per platform.",
            file=sys.stderr,
        )

    series = collections.defaultdict(list)
    for r in rows:
        m = r.get("metrics") or {}
        ttft = m.get("p90_ttft")
        point = {
            "conc": r.get("conc"),
            "p90_intvty": m.get("p90_intvty"),
            "p90_e2e_norm": derived.get(str(r.get("id"))),
            "tput_per_chip": m.get("tput_per_gpu"),
            # Same extra axis candidates the local converter emits, in the same
            # units: the API reports latency in seconds, our exports in ms.
            "output_tput_per_chip": m.get("output_tput_per_gpu"),
            "p90_ttft_ms": (ttft * 1000.0) if ttft is not None else None,
            "p90_e2el_s": m.get("p90_e2el"),
            "id": r.get("id"),
        }
        key = f"{r.get('hardware')}_{r.get('framework')}"
        if split_shapes:
            key += f"_{r.get('isl')}x{r.get('osl')}"
        series[key].append(point)
    for points in series.values():
        points.sort(key=lambda p: (p["conc"] is None, p["conc"]))

    blob_out = json.dumps(dict(series), indent=1)
    if args.out:
        with open(args.out, "w") as f:
            f.write(blob_out + "\n")
        print(f"wrote {args.out}", file=sys.stderr)
        for key, points in sorted(series.items()):
            print(f"  {key:<22} {len(points):>2} points", file=sys.stderr)
    else:
        print(blob_out)


if __name__ == "__main__":
    main()
