#!/usr/bin/env python3
"""boundary_budget.py -- arithmetic screening for AMD fusion boundaries.

ESTIMATE ONLY. This checks *declared* numbers against *declared* per-generation
limits. It is not a proof: the register allocator (amdc regplan / region_report)
and the semantic verifier are the judges. Stdlib only; output is ASCII so it is
safe on any console codepage.

Usage
  python boundary_budget.py --self-test
  python boundary_budget.py --plan plan.json --gfx gfx950

Plan format (only the keys you need; unknown keys are ignored)
{
  "gfx": "gfx950",
  "kernel": {"name": "mlp", "threads": 256, "wgs_per_wgp": 2},
  "lds_regions": {"ab": 140000, "acc": 32768},
  "lds_layout": [{"region": "ab", "base": 0, "size": 140000}],
  "stages": [
    {"id": "gemm", "vgprs": 200, "agprs": 128, "lds_bytes": 172000, "barriers": 2,
     "lds": ["ab"]}
  ],
  "boundaries": [
    {"name": "tile->epilogue", "class": "C0", "scope": "wave",
     "store": "vgpr", "roles_equal": true,
     "producer_table": [], "consumer_table": [],
     "sync": {"kind": "none", "counter": "vm", "slack": 0},
     "barrier_phase": "ANY", "cut": false,
     "inflight": {"tensor": 0}, "ring_depth": 0,
     "lds": {"freed": [], "reused": []}}
  ],
  "comm": [
    {"name": "k2b_allreduce", "kind": "all_reduce", "space": "peer", "ranks": 4,
     "payload_bytes": 4096, "via": "in_kernel",
     "sync": {"scope": "system", "kind": "counted"},
     "tagged_pair": true, "alloc_align": 4096, "poll_specs": 8,
     "in_flight_steps": 1, "grid_resident": true,
     "producer_stage": "wo_b", "poller_stage": "slice",
     "link_bpc": 32}
  ]
}

`comm[]` follows references/comm-fusion-amd.md: (region, writer, poller, Space) plus the
hand-off primitive. Set `link_bpc` only from your own measured link rate; the tool never
assumes one (no XGMI bandwidth is assumed, see comm-fusion-amd.md 7.1).
"""

import argparse
import json
import math
import sys

# --- per-generation limits -------------------------------------------------
# Sources: references/amd-hw-gates.md (kernel-wiki page-ids there).
GFX = {
    "gfx942": dict(
        arch="mi300", wave=64, lds_limit=64 * 1024, lds_gran=512, lds_banks=32,
        vgpr_per_simd=512, vgpr_gran=16, vgpr_total_per_wave=512,
        max_waves_per_simd=8, barriers=32, tdm=False,
    ),
    "gfx950": dict(
        arch="mi350", wave=64, lds_limit=160 * 1024, lds_gran=1280, lds_banks=64,
        vgpr_per_simd=512, vgpr_gran=8, vgpr_per_class=256,
        max_waves_per_simd=8, barriers=16, tdm=False, lds_read_bpc=256,
    ),
    "gfx1250": dict(
        arch="mi400", wave=32, lds_limit=320 * 1024, lds_pool=384 * 1024,
        lds_seg=64 * 1024, lds_gran=2048, lds_banks=64,
        vgpr_per_simd=1024, vgpr_gran=16, vgpr_blocks=64,
        max_waves_per_simd=10,  # unresolved: 10 or 16
        barriers_per_wg=16, barriers_pool_per_wgp=64,
        tdm=True, tdm_xack_per_wave=3, tdm_xack_per_simd=6, tdm_total_per_wave=63,
    ),
}

FAIL, WARN, INFO = "FAIL", "WARN", "INFO"


def add(out, level, code, msg):
    out.append((level, code, msg))


# --- checks ---------------------------------------------------------------
def lds_total(plan):
    regions = plan.get("lds_regions")
    if regions:
        return sum(int(v) for v in regions.values()), "lds_regions"
    total = 0
    for st in plan.get("stages", []):
        total += int(st.get("lds_bytes", 0))
    return total, "sum(stages.lds_bytes)"


def check_lds(g, plan, out):
    total, how = lds_total(plan)
    lim = g["lds_limit"]
    add(out, INFO, "LDS-TOTAL", "%d B (%s) vs limit %d B" % (total, how, lim))
    if total > lim:
        add(out, FAIL, "LDS-CAP",
            "declared LDS %d B exceeds %s per-workgroup limit %d B" % (total, g["arch"], lim))
    gran = g["lds_gran"]
    for st in plan.get("stages", []):
        b = int(st.get("lds_bytes", 0))
        if b and b % gran:
            add(out, WARN, "LDS-GRAN",
                "stage %r lds_bytes=%d not a multiple of %d -> rounds up to %d"
                % (st.get("id"), b, gran, gran * math.ceil(b / gran)))
    for r, size in (plan.get("lds_regions") or {}).items():
        if size > lim:
            add(out, FAIL, "LDS-REGION", "region %r %d B exceeds LDS limit" % (r, size))
    # gfx1250: LDS pool is 384 KiB but only <=320 KiB is LDS; the rest is WGP cache.
    if "lds_pool" in g:
        if total > g["lds_limit"]:
            pass  # already reported
        elif total > g["lds_pool"] - g["lds_seg"]:
            add(out, WARN, "LDS-POOL",
                "LDS %d B leaves <64 KiB WGP$ in the %d B pool; stages relying on WGP$ hits "
                "cannot coexist" % (total, g["lds_pool"]))


def check_lds_segments(g, plan, out):
    if "lds_seg" not in g:
        return  # pre-gfx1250 has no segmented LDS pool
    layout = plan.get("lds_layout")
    if not layout:
        add(out, INFO, "LDS-SEG", "no lds_layout -> 64 KiB segment check skipped (declare base/size to enable)")
        return
    seg = g["lds_seg"]
    for b in plan.get("boundaries", []):
        st = b.get("store", "")
        if not st.startswith("lds:"):
            continue
        region = st.split(":", 1)[1]
        prod = next((x for x in layout if x.get("region") == region), None)
        cons = b.get("consumer_region")
        if not prod:
            add(out, WARN, "LDS-SEG", "boundary %r store lds:%r has no lds_layout entry" % (b.get("name"), region))
            continue
        if cons:
            c = next((x for x in layout if x.get("region") == cons), None)
            if c and (prod["base"] // seg) == (c["base"] // seg):
                add(out, FAIL, "LDS-SEG",
                    "boundary %r producer %r and consumer %r share a 64 KiB segment -> "
                    "LDS read drops 512->256 B/clk" % (b.get("name"), region, cons))


def check_regs(g, plan, out):
    k = plan.get("kernel", {})
    threads = int(k.get("threads", g["wave"]))
    if threads <= 0:
        add(out, FAIL, "REG-THREADS", "kernel.threads must be > 0")
        return 1
    waves = math.ceil(threads / g["wave"])
    waves_per_simd = math.ceil(waves / 4)
    v = 0
    for st in plan.get("stages", []):
        v = max(v, int(st.get("vgprs", 0)) + int(st.get("agprs", 0)))
    if v <= 0:
        add(out, WARN, "REG-NONE", "no stage declares vgprs/agprs -> register check skipped")
        return waves_per_simd
    if g["arch"] == "mi400":
        blocks = math.ceil(v / 16)
        cap = min(g["max_waves_per_simd"], g["vgpr_blocks"] // max(blocks, 1))
        add(out, INFO, "REG-CAP",
            "%d VGPR/AGPR -> %d x16 blocks; %d waves/SIMD fit (cap unresolved: 10 or 16)"
            % (v, blocks, cap))
        if v > 256:
            add(out, WARN, "REG-MSB",
                "%d > 256 registers needs VGPR-MSB; TDM/buffer VADDR3-4 & RSRC only address V0-255"
                % v)
    else:
        gran = g["vgpr_gran"]
        alloc = gran * math.ceil(v / gran)
        cap = min(g["max_waves_per_simd"], max(g["vgpr_per_simd"] // alloc, 0))
        add(out, INFO, "REG-CAP", "%d regs -> alloc %d (gran %d); %d waves/SIMD fit" % (v, alloc, gran, cap))
        if "vgpr_total_per_wave" in g and v > g["vgpr_total_per_wave"]:
            add(out, FAIL, "REG-TOTAL", "%d exceeds %d regs/wave" % (v, g["vgpr_total_per_wave"]))
    if "vgpr_per_class" in g:
        for st in plan.get("stages", []):
            if int(st.get("vgprs", 0)) > g["vgpr_per_class"]:
                add(out, FAIL, "REG-CLASS", "stage %r uses %d Arch VGPR > %d" % (st.get("id"), st["vgprs"], g["vgpr_per_class"]))
            if int(st.get("agprs", 0)) > g["vgpr_per_class"]:
                add(out, FAIL, "REG-CLASS", "stage %r uses %d AccVGPR > %d" % (st.get("id"), st["agprs"], g["vgpr_per_class"]))
    if waves_per_simd > cap:
        add(out, FAIL, "REG-OCC",
            "CTA needs %d waves/SIMD (%d waves total) but registers allow only %d"
            % (waves_per_simd, waves, cap))
    return waves_per_simd


def check_barriers(g, plan, out):
    total = sum(int(st.get("barriers", 0)) for st in plan.get("stages", []))
    if "barriers_per_wg" in g:
        if total > g["barriers_per_wg"]:
            add(out, FAIL, "BAR-RES", "%d named barriers > %d per WG" % (total, g["barriers_per_wg"]))
        wgs = plan.get("kernel", {}).get("wgs_per_wgp")
        if wgs:
            need = int(wgs) * max(total, 1)
            if need > g["barriers_pool_per_wgp"]:
                add(out, FAIL, "BAR-POOL", "%d WG x %d bars = %d > %d pool/WGP" % (wgs, total, need, g["barriers_pool_per_wgp"]))
        if plan.get("kernel", {}).get("threads") == 32:
            add(out, INFO, "BAR-EXEMPT", "single-wave WG: no barrier allocated, exempt from the 32-WG cap")
    else:
        add(out, INFO, "BAR-TOTAL", "%d barriers vs %d per CU" % (total, g["barriers"]))
        if total > g["barriers"]:
            add(out, FAIL, "BAR-RES", "%d barriers > %d per CU" % (total, g["barriers"]))


def check_boundaries(g, plan, out, waves_per_simd):
    for b in plan.get("boundaries", []):
        name = b.get("name", "?")
        cls = str(b.get("class", "")).upper()
        scope = str(b.get("scope", "")).lower()
        store = str(b.get("store", ""))
        cut = bool(b.get("cut", False))
        sync = b.get("sync") or {}
        infl = b.get("inflight") or {}

        if cls == "C4" and not cut:
            add(out, FAIL, "B-C4", "boundary %r is C4 (HBM) but not cut" % name)
        if scope in ("none", "grid") and not cut:
            add(out, FAIL, "B-SCOPE", "boundary %r scope=%s must be cut" % (name, scope))
        if cls == "C3" and not store.startswith("lds:"):
            add(out, WARN, "B-C3", "boundary %r declares C3 but store=%r (expected lds:<region>)" % (name, store))
        if cls in ("C0", "C1") and not (b.get("producer_table") and b.get("consumer_table")):
            add(out, WARN, "B-C0", "boundary %r declares %s without producer/consumer tables -> unverifiable" % (name, cls))
        if cls == "C2" and b.get("nreg"):
            add(out, INFO, "B-C2", "boundary %r C2 estimate = 2*%d+1 = %d instructions" % (name, b["nreg"], 2 * int(b["nreg"]) + 1))
        if sync.get("kind") == "barrier" and scope == "wave":
            add(out, WARN, "B-BAR", "boundary %r is wave-scope but requests a barrier" % name)
        if str(sync.get("counter", "")).lower() == "xack":
            add(out, FAIL, "B-XACK", "boundary %r waits on XACK; XACK is not data-ready (use tensor counter)" % name)
        if b.get("in_clause"):
            add(out, FAIL, "B-TDM-CLAUSE", "boundary %r puts TDM in a clause (not allowed)" % name)
        if int(b.get("workgroup_mask", 0)) and not b.get("in_cluster", False):
            add(out, FAIL, "B-TDM-MASK", "boundary %r uses workgroup_mask!=0 outside a cluster (hang/corruption)" % name)
        tensor = int(infl.get("tensor", 0))
        if tensor:
            if not g["tdm"]:
                add(out, FAIL, "B-TDM-GFX", "boundary %r requests TDM in-flight on %s (no TDM)" % (name, g["arch"]))
            else:
                ring = int(b.get("ring_depth", 0))
                if ring < tensor:
                    add(out, FAIL, "B-RING",
                        "boundary %r ring_depth=%d < in-flight %d -> silent data corruption"
                        % (name, ring, tensor))
                if tensor > g["tdm_xack_per_wave"]:
                    add(out, FAIL, "B-TDM-XACK", "boundary %r in-flight %d > %d/wave to XACK" % (name, tensor, g["tdm_xack_per_wave"]))
                if tensor * max(waves_per_simd, 1) > g["tdm_xack_per_simd"]:
                    add(out, WARN, "B-TDM-SIMD", "boundary %r in-flight %d x %d waves/SIMD > %d to XACK" % (name, tensor, waves_per_simd, g["tdm_xack_per_simd"]))
                if tensor > g["tdm_total_per_wave"]:
                    add(out, FAIL, "B-TDM-TOT", "boundary %r in-flight %d > %d/wave to completion" % (name, tensor, g["tdm_total_per_wave"]))
        # async pair: overlapping LDS targets are undefined
        if b.get("async") and store.startswith("lds:"):
            if b.get("overlapping_lds"):
                add(out, FAIL, "B-ASYNC", "boundary %r: async loads write an overlapping LDS region" % name)
        # producer/consumer bandwidth balance for a fused pair
        prod = b.get("tdm_produce_bpc")
        cons = b.get("lds_consume_bpc")
        if prod and cons and cons > 2 * prod:
            add(out, WARN, "B-BW", "boundary %r consumer %d B/clk vs producer %d B/clk (>2x) -> producer-bound" % (name, cons, prod))
        # role equality is checked by the verifier; flag missing declaration
        if b.get("roles_equal") is None:
            add(out, INFO, "B-ROLES", "boundary %r declares no roles_equal -> role check skipped" % name)


COMM_KINDS = {
    "ar", "allreduce", "all_reduce", "rs", "reduce_scatter", "ag", "all_gather",
    "a2a", "all_to_all", "p2p", "dispatch", "combine",
}
POLL_MAX = 12          # mono/device/sync.py:20 -- poll specs per batch
IPC_PAGE = 4096        # hipIpcGetMemHandle: whole 4 KiB pages


def check_comm(plan, out):
    """Communication-boundary screening. Field names follow references/comm-fusion-amd.md."""
    comms = plan.get("comm") or []
    if not comms:
        return
    for c in comms:
        name = c.get("name", "?")
        kind = str(c.get("kind", "")).lower()
        space = str(c.get("space", "")).lower()
        ranks = int(c.get("ranks", 1))
        payload = int(c.get("payload_bytes", 0))
        via = str(c.get("via", "")).lower()
        sync = c.get("sync") or {}
        scope = str(sync.get("scope", "")).lower()
        skind = str(sync.get("kind", "")).lower()

        if kind not in COMM_KINDS:
            add(out, WARN, "C-KIND", "comm %r unknown kind %r" % (name, kind))
        if ranks > 1 and space != "peer":
            add(out, FAIL, "C-SPACE",
                "comm %r spans %d ranks but space=%r (cross-rank requires peer)" % (name, ranks, space))
        if via == "in_kernel" and ranks > 1:
            if scope not in ("system", "sys"):
                add(out, FAIL, "C-SCOPE",
                    "comm %r fused in-kernel across ranks with scope=%r (needs system)" % (name, scope))
            if skind == "barrier":
                add(out, FAIL, "C-BARRIER",
                    "comm %r orders cross-rank with a (workgroup) barrier" % name)
            if not c.get("grid_resident"):
                add(out, WARN, "C-RESIDENT",
                    "comm %r fused in-kernel but grid co-residency not declared" % name)
        # two hand-off primitives: tagged pair vs plain word + separate flag
        if c.get("separate_flag") and not c.get("drain_before_flag"):
            add(out, FAIL, "C-DRAIN",
                "comm %r uses plain word + separate flag without s_waitcnt(vmcnt=0)+barrier" % name)
        if c.get("cached_peer_buffer"):
            add(out, FAIL, "C-CACHED", "comm %r uses a cached peer buffer (must be uncached/fine-grained)" % name)
        if c.get("freed_polled_page"):
            add(out, FAIL, "C-FREE", "comm %r frees a polled uncached page (rank-inconsistent reuse)" % name)
        if int(c.get("in_flight_steps", 1)) > 1:
            add(out, FAIL, "C-INFLIGHT", "comm %r pipelines across steps (in-flight must be 1 step)" % name)
        if c.get("pipelined_across_steps"):
            add(out, FAIL, "C-INFLIGHT", "comm %r pipelines across steps (tag clears each step)" % name)
        if int(c.get("poll_specs", 0)) > POLL_MAX:
            add(out, FAIL, "C-POLL", "comm %r polls %d specs > %d per batch" % (name, c["poll_specs"], POLL_MAX))
        align = int(c.get("alloc_align", 0))
        if space == "peer":
            if align and align % IPC_PAGE:
                add(out, FAIL, "C-ALIGN", "comm %r alloc_align=%d not a whole 4 KiB page" % (name, align))
            elif not align:
                add(out, INFO, "C-ALIGN", "comm %r declares no alloc_align (IPC requires 4 KiB pages)" % name)
        # capacity: a tagged pair carries payload+tag in one store -> 2x
        tagged = bool(c.get("tagged_pair", True))
        need = payload * 2 if tagged else payload
        if payload:
            add(out, INFO, "C-CAP", "comm %r capacity estimate = %d B (%s)" % (name, need, "payload x2 (tagged pair)" if tagged else "payload only"))
        # pricing: never guess a link bandwidth
        lbw = c.get("link_bpc")
        if ranks > 1 and not lbw:
            add(out, INFO, "C-PRICE",
                "comm %r has no link_bpc -> not priced; no measured cross-rank bandwidth is assumed" % name)
        elif lbw and payload:
            cycles = ranks * payload / float(lbw)
            add(out, INFO, "C-PRICE",
                "comm %r push-to-all = %d x %d B / %d B/cyc = %.1f cycles (visibility/sync not included)"
                % (name, ranks, payload, lbw, cycles))
        for key in ("producer_stage", "poller_stage"):
            if not c.get(key):
                add(out, WARN, "C-ENDPOINT", "comm %r missing %s (needs (region, writer, poller, Space))" % (name, key))


def evaluate(plan, gfx=None):
    gfx = gfx or plan.get("gfx")
    if gfx not in GFX:
        return None, [(FAIL, "GFX", "unknown/unsupported gfx target %r; declared limits exist only for %s"
                       % (gfx, ", ".join(sorted(GFX))))]
    g = GFX[gfx]
    out = []
    add(out, INFO, "GFX", "%s -> %s (wave%d)" % (gfx, g["arch"], g["wave"]))
    check_lds(g, plan, out)
    check_lds_segments(g, plan, out)
    waves_per_simd = check_regs(g, plan, out)
    check_barriers(g, plan, out)
    check_boundaries(g, plan, out, waves_per_simd or 1)
    check_comm(plan, out)
    return g, out


# --- self test ------------------------------------------------------------
def _plan(**kw):
    base = {"gfx": "gfx950", "kernel": {"threads": 256}, "stages": [], "boundaries": []}
    base.update(kw)
    return base


def _codes(out, level=None):
    return {c for (lv, c, _) in out if level is None or lv == level}


def self_test():
    cases = []

    def case(name, plan, gfx, expect_fail=(), expect_warn=(), expect_pass_codes=()):
        _, out = evaluate(plan, gfx)
        fails, warns, codes = _codes(out, FAIL), _codes(out, WARN), _codes(out)
        ok = (set(expect_fail) <= fails) and (set(expect_warn) <= warns) and (set(expect_pass_codes) <= codes)
        if expect_fail or expect_warn:
            ok = ok and not (set(expect_fail) & warns) and not (set(expect_warn) & fails)
        cases.append((name, ok, sorted(fails), sorted(warns)))

    # 1 LDS capacity on gfx950 (160 KiB)
    case("lds-cap-fail", _plan(stages=[{"id": "a", "lds_bytes": 200 * 1024}]), "gfx950", expect_fail={"LDS-CAP"})
    case("lds-cap-pass", _plan(stages=[{"id": "a", "lds_bytes": 160 * 1024}]), "gfx950")
    # 2 granularity warning (1280 B on gfx950)
    case("lds-gran-warn", _plan(stages=[{"id": "a", "lds_bytes": 1000}]), "gfx950", expect_warn={"LDS-GRAN"})
    # 3 gfx1250 segment conflict halves LDS read bandwidth
    case("lds-seg-fail",
         _plan(gfx="gfx1250",
               lds_layout=[{"region": "p", "base": 0, "size": 32768}, {"region": "c", "base": 4096, "size": 32768}],
               boundaries=[{"name": "b", "class": "C3", "scope": "block", "store": "lds:p", "consumer_region": "c"}]),
         "gfx1250", expect_fail={"LDS-SEG"})
    # 4 register occupancy cliff: 200 regs -> alloc 200 -> only 2 waves/SIMD,
    #   but a 1024-thread CTA needs 4 waves/SIMD -> fails
    case("reg-cliff",
         _plan(kernel={"threads": 1024}, stages=[{"id": "a", "vgprs": 200}]),
         "gfx950", expect_fail={"REG-OCC"})
    # 5 64 regs on gfx950 -> 8 waves fit
    case("reg-fit", _plan(kernel={"threads": 512}, stages=[{"id": "a", "vgprs": 64}]), "gfx950")
    # 6 per-class 256 limit
    case("reg-class", _plan(stages=[{"id": "a", "vgprs": 300}]), "gfx950", expect_fail={"REG-CLASS"})
    # 7 barrier budget 16 on gfx950
    case("bar-fail", _plan(stages=[{"id": "a", "barriers": 20}]), "gfx950", expect_fail={"BAR-RES"})
    # 8 ring depth < in-flight -> corruption
    case("ring-fail",
         _plan(gfx="gfx1250", stages=[{"id": "a", "vgprs": 64}],
               boundaries=[{"name": "t", "class": "C3", "scope": "block", "store": "lds:x",
                            "inflight": {"tensor": 3}, "ring_depth": 2}]),
         "gfx1250", expect_fail={"B-RING"})
    # 9 XACK as readiness is invalid
    case("xack-fail",
         _plan(gfx="gfx1250", boundaries=[{"name": "t", "class": "C3", "scope": "block",
                                           "store": "lds:x", "sync": {"counter": "xack"}}]),
         "gfx1250", expect_fail={"B-XACK"})
    # 10 C4 not cut
    case("c4-fail", _plan(boundaries=[{"name": "h", "class": "C4", "scope": "grid", "store": "global", "cut": False}]),
         "gfx950", expect_fail={"B-C4", "B-SCOPE"})
    # 11 TDM on gfx950 is a hard fail
    case("tdm-gfx", _plan(boundaries=[{"name": "t", "class": "C3", "scope": "block", "store": "lds:x",
                                       "inflight": {"tensor": 2}}]), "gfx950", expect_fail={"B-TDM-GFX"})
    # 12 unknown gfx refused
    _, out = evaluate(_plan(), "gfx9999")
    cases.append(("gfx-unknown", {"GFX"} <= _codes(out, FAIL), ["GFX"], []))

    # 13-19 communication boundary screening (four-tuple + hand-off primitive rules)
    base_comm = dict(name="ar", kind="all_reduce", space="peer", ranks=4, payload_bytes=4096,
                     via="in_kernel", sync={"scope": "system", "kind": "counted"},
                     tagged_pair=True, alloc_align=4096, poll_specs=8, in_flight_steps=1,
                     producer_stage="wo_b", poller_stage="slice", grid_resident=True, link_bpc=32)
    _, o = evaluate(_plan(comm=[dict(base_comm)]), "gfx950")
    cases.append(("comm-peer-ok", not _codes(o, FAIL), sorted(_codes(o, FAIL)), sorted(_codes(o, WARN))))
    for cid, patch, exp in [
        ("comm-scope-fail", {"sync": {"scope": "device", "kind": "counted"}}, {"C-SCOPE"}),
        ("comm-barrier-fail", {"sync": {"scope": "system", "kind": "barrier"}}, {"C-BARRIER"}),
        ("comm-drain-fail", {"separate_flag": True, "drain_before_flag": False}, {"C-DRAIN"}),
        ("comm-poll-fail", {"poll_specs": 32}, {"C-POLL"}),
        ("comm-inflight-fail", {"in_flight_steps": 2}, {"C-INFLIGHT"}),
        ("comm-space-fail", {"space": "scratch"}, {"C-SPACE"}),
    ]:
        _, o = evaluate(_plan(comm=[dict(base_comm, **patch)]), "gfx950")
        fails = _codes(o, FAIL)
        cases.append((cid, exp <= fails, sorted(fails), sorted(_codes(o, WARN))))

    bad = [c for c in cases if not c[1]]
    for name, ok, fails, warns in cases:
        print("%-16s %s  fail=%s warn=%s" % (name, "PASS" if ok else "FAIL", fails, warns))
    print("\nself-test: %d/%d passed" % (len(cases) - len(bad), len(cases)))
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser(description="Arithmetic screening for AMD fusion boundaries (estimate only).")
    ap.add_argument("--plan", help="lowering plan JSON")
    ap.add_argument("--gfx", help="override gfx target")
    ap.add_argument("--json", action="store_true", help="emit findings as JSON")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.plan:
        ap.print_help()
        return 2
    with open(a.plan, "r", encoding="utf-8") as f:
        plan = json.load(f)
    _, out = evaluate(plan, a.gfx)
    if a.json:
        print(json.dumps([{"level": lv, "code": c, "msg": m} for lv, c, m in out], indent=2))
    else:
        for lv, c, m in out:
            print("[%-4s] %-14s %s" % (lv, c, m))
    n_fail = sum(1 for lv, _, _ in out if lv == FAIL)
    print("\n%d FAIL / %d WARN / %d INFO -- estimate only, not a proof"
          % (n_fail, sum(1 for lv, _, _ in out if lv == WARN), sum(1 for lv, _, _ in out if lv == INFO)))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
