#!/usr/bin/env python3
"""InferenceX-style throughput-vs-interactivity charts, driven by a JSON config.

One chart per interactivity definition. They are NOT interchangeable, and mixing
them across series is the easiest way to publish a misleading comparison:

  p90_intvty          = 1 / p90(ITL)                  decode speed, excludes TTFT
  p90_e2e_norm        = 1 / p90(latency / out_tokens)  includes TTFT

Every series is reduced to its Pareto frontier ("Optimal Only" on the site): a
point survives only if nothing beats it on both axes at once. Applying it to all
series keeps the comparison fair instead of flattering whoever swept more points.

Usage:
    plot_curves.py --config chart.json [--out-dir DIR] [--dry-run]

Config paths are resolved relative to the config file. See references/config.md.
"""

import argparse
import json
import os
import re
import sys


def esc(text):
    """matplotlib reads $...$ as mathtext, which silently eats a "$/chip/hr" or
    a "per $1" in a label. Escape any bare dollar sign for display."""
    return re.sub(r"(?<!\\)\$", r"\\$", text)


def _mpl():
    """Imported lazily so --dry-run (and the Pareto summary) works on a host
    without matplotlib -- only rendering actually needs it."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patheffects as pe

    return plt, pe


# InferenceX dark deck. Override per-config with "theme".
THEME = {
    "surface": "#0d0f12",
    "panel": "#14171c",
    "ink": "#e8eaed",
    "ink_muted": "#9aa0a8",
    "grid": "#252a31",
}


# The two views the InferenceX site publishes, and the default when a config
# names no charts of its own. Same y axis, same data, one per interactivity
# definition -- plotting both is what stops the two from being conflated.
DEFAULT_CHARTS = [
    {
        "x_key": "p90_e2e_norm",
        "out": "tput_vs_e2e_norm_interactivity.png",
        "xlabel": "P90 E2E Normalized Interactivity (tok/s/user)",
        "title": "{prefix} — Token Throughput per Chip vs P90 E2E Normalized Interactivity",
        "note": "includes TTFT: 1 / p90(request latency / output tokens)",
    },
    {
        "x_key": "p90_intvty",
        "out": "tput_vs_interactivity.png",
        "xlabel": "P90 Interactivity (tok/s/user)",
        "title": "{prefix} — Token Throughput per Chip vs P90 Interactivity",
        "note": "decode only, excludes TTFT: 1 / p90(inter-token latency)",
    },
]


def charts_of(cfg):
    """Config charts, else the two defaults named after `title_prefix`.

    A config that only has to say "our sweep vs these reference series" should
    not have to restate the axis labels every time; one that wants a different
    axis writes `charts` and takes over completely.
    """
    if cfg.get("charts"):
        return cfg["charts"]
    prefix = cfg.get("title_prefix", "Serving comparison")
    file_prefix = cfg.get("out_prefix", "")
    return [
        dict(c, title=c["title"].format(prefix=prefix), out=f"{file_prefix}{c['out']}")
        for c in DEFAULT_CHARTS
    ]


def pareto(points, x_better="higher", y_better="higher"):
    """Optimal-only view: drop anything beaten on both axes at once.

    Points are (x, y, conc); only the first two take part in the comparison.

    Direction matters and is not always "higher is better": on a TTFT or latency
    axis the good end is the low one, and the default comparison would keep
    exactly the wrong points there. Charts declare it per axis.
    """

    def beats(q, p):
        x_ok = q[0] >= p[0] if x_better == "higher" else q[0] <= p[0]
        y_ok = q[1] >= p[1] if y_better == "higher" else q[1] <= p[1]
        return x_ok and y_ok and q != p

    keep = [p for p in points if not any(beats(q, p) for q in points)]
    return sorted(keep)


def load_config(path):
    with open(path) as f:
        cfg = json.load(f)
    cfg["_base"] = os.path.dirname(os.path.abspath(path))
    return cfg


def load_data(cfg):
    """Merge the config's data sources into {series_key: [point dict, ...]}.

    A source without "key" must hold {series_key: [...]}; one with "key" may hold
    either a bare list or a dict whose values are the points.
    """
    data = {}
    for src in cfg["data"]:
        path = os.path.join(cfg["_base"], src["file"])
        with open(path) as f:
            blob = json.load(f)
        key = src.get("key")
        if key is None:
            if not isinstance(blob, dict):
                sys.exit(f'{path}: a source without "key" must be a dict of series')
            data.update(blob)
        else:
            data[key] = blob if isinstance(blob, list) else list(blob.values())
    return data


def series_points(data, spec, chart, cfg):
    """Pareto-reduced (x, y, conc) for one series, or [] when it has no data."""
    rows = data.get(spec["key"])
    if not rows:
        return []
    xkey = chart["x_key"]
    ykey = cfg.get("y_key", "tput_per_chip")
    return pareto(
        [
            (r[xkey], r[ykey], r.get("conc"))
            for r in rows
            if r.get(xkey) and r.get(ykey)
        ],
        chart.get("x_better", "higher"),
        cfg.get("y_better", "higher"),
    )


def draw(chart, data, cfg, out_dir):
    plt, pe = _mpl()
    theme = dict(THEME, **cfg.get("theme", {}))
    fig, ax = plt.subplots(
        figsize=tuple(cfg.get("figsize", [13, 7.4])), dpi=cfg.get("dpi", 170)
    )
    fig.patch.set_facecolor(theme["surface"])
    ax.set_facecolor(theme["panel"])

    xmax = 0
    drawn = []
    for spec in cfg["series"]:
        pts = series_points(data, spec, chart, cfg)
        if not pts:
            print(f"    (no data for series {spec['key']!r}, skipped)")
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        xmax = max(xmax, max(xs))
        ax.plot(
            xs,
            ys,
            ls=spec.get("ls", "-"),
            color=spec["color"],
            lw=spec.get("lw", 2.0),
            marker=spec.get("marker", "o"),
            ms=spec.get("ms", 6),
            markerfacecolor=spec["color"],
            markeredgecolor=theme["panel"],
            markeredgewidth=1.2,
            label=spec["label"],
            zorder=spec.get("z", 3),
            solid_capstyle="round",
            dash_capstyle="round",
        )
        drawn.append((spec, pts))

        # Per-point concurrency. Curves that converge would stack ~30 of these on
        # top of each other, so alternate the side and keep them small; the
        # stroke keeps them legible where another curve runs underneath.
        if cfg.get("annotate_concurrency", True):
            for i, (px, py, pc) in enumerate(pts):
                if pc is None:
                    continue
                off = (0, 11) if (i % 2 == 0) else (0, -15)
                ax.annotate(
                    f"{pc}",
                    (px, py),
                    textcoords="offset points",
                    xytext=off,
                    ha="center",
                    color=spec["color"],
                    fontsize=7.5,
                    zorder=9,
                    alpha=0.95,
                    path_effects=[
                        pe.withStroke(linewidth=2.6, foreground=theme["panel"])
                    ],
                )

    ymax = cfg["y_max"]

    # Direct labels. Hue alone cannot carry identity here -- a red/pink/green deck
    # collapses under deuteranopia -- so every curve needs its name written on it.
    # But the curves converge at the low-throughput end, where a naive "label the
    # last point" rule stacks three labels on top of each other. Anchor each label
    # at the point where its own curve is furthest from every other curve instead.
    def norm(pt):
        return (pt[0] / (xmax * 1.06), pt[1] / ymax)

    placed = []
    for spec, pts in drawn:
        others = [q for s2, ps in drawn if s2["key"] != spec["key"] for q in ps]

        def clearance(cand, others=others):
            if not others:
                return 1.0
            cx, cy = norm(cand)
            return min(
                ((cx - ox) ** 2 + (cy - oy) ** 2) ** 0.5
                for ox, oy in (norm(o) for o in others)
            )

        # Best first, then walk down the ranking until the label also clears the
        # subtitle band and every label already placed. Ranking alone is not
        # enough: two curves can each be furthest from everything in the same
        # corner, and their labels then land on top of each other.
        for cand in sorted(pts, key=clearance, reverse=True):
            nx, ny = norm(cand)
            if ny > 0.92:
                continue
            if any(
                ((nx - px) ** 2 + (ny - py) ** 2) ** 0.5 < 0.13 for px, py in placed
            ):
                continue
            best = cand
            break
        else:
            best = max(pts, key=clearance)
        placed.append(norm(best))

        # push the text away from the plot's centre of mass so it lands in open
        # space, and keep it inside the canvas when the anchor sits near an edge
        dy = 30 if best[1] > ymax * 0.44 else -34
        nx = best[0] / (xmax * 1.06)
        ha = "right" if nx > 0.88 else ("left" if nx < 0.12 else "center")
        ax.annotate(
            esc(spec["label"]),
            (best[0], best[1]),
            textcoords="offset points",
            xytext=(0, dy),
            ha=ha,
            color=spec["color"],
            fontsize=9.5,
            fontweight="bold",
            zorder=8,
            arrowprops=dict(
                arrowstyle="-",
                color=spec["color"],
                lw=1.0,
                alpha=0.55,
                shrinkA=1,
                shrinkB=5,
            ),
            path_effects=[pe.withStroke(linewidth=3.5, foreground=theme["panel"])],
        )

    ax.set_xlabel(
        esc(chart["xlabel"]), color=theme["ink_muted"], fontsize=11, labelpad=9
    )
    ax.set_ylabel(
        esc(cfg.get("y_label", "Token Throughput per Chip (tok/s/chip)")),
        color=theme["ink_muted"],
        fontsize=11,
        labelpad=9,
    )
    ax.set_title(
        esc(chart["title"]),
        color=theme["ink"],
        fontsize=13.5,
        fontweight="bold",
        loc="left",
        pad=34,
    )
    note_bits = [chart["note"], "Optimal-only (Pareto) view"]
    if cfg.get("annotate_concurrency", True):
        note_bits.append("point labels = concurrency")
    if cfg.get("subtitle_extra"):
        note_bits.append(cfg["subtitle_extra"])
    ax.text(
        0,
        1.012,
        esc("   |   ".join(note_bits)),
        transform=ax.transAxes,
        color=theme["ink_muted"],
        fontsize=9,
    )

    ax.grid(True, color=theme["grid"], lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_color(theme["grid"])
    ax.tick_params(colors=theme["ink_muted"], labelsize=10)
    ax.set_xlim(0, xmax * 1.06)
    ax.set_ylim(0, ymax)
    step = cfg.get("y_tick_step", 1000)
    ticks = list(range(0, int(ymax) + 1, int(step)))
    ax.set_yticks(ticks)
    if cfg.get("y_tick_k", True):
        ax.set_yticklabels([f"{v // 1000}k" if v else "0" for v in ticks])

    leg = ax.legend(
        loc=cfg.get("legend_loc", "upper right"),
        frameon=True,
        facecolor=theme["panel"],
        edgecolor=theme["grid"],
        labelcolor=theme["ink"],
        fontsize=10,
    )
    leg.get_frame().set_alpha(0.95)
    fig.tight_layout()

    out = os.path.join(out_dir, chart["out"])
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fig.savefig(out, facecolor=theme["surface"], bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    report(chart, data, cfg)


def report(chart, data, cfg):
    """The text version of the chart -- diff this between runs, not the pixels."""
    for spec in cfg["series"]:
        pts = series_points(data, spec, chart, cfg)
        if pts:
            concs = ",".join(str(p[2]) for p in pts)
            print(
                f"    {spec['label']:30} {len(pts):>2} pts  peak {max(p[1] for p in pts):>7,.0f}"
                f"  conc {concs}"
            )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--config", required=True, help="chart config JSON")
    ap.add_argument("--out-dir", help="override the config's out_dir")
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="print the Pareto summary for every chart, write no files",
    )
    args = ap.parse_args()

    cfg = load_config(args.config)
    data = load_data(cfg)
    out_dir = args.out_dir or os.path.join(cfg["_base"], cfg.get("out_dir", "."))

    for chart in charts_of(cfg):
        if args.dry_run:
            print(f"[dry-run] {chart['out']}  x={chart['x_key']}")
            report(chart, data, cfg)
        else:
            draw(chart, data, cfg, out_dir)


if __name__ == "__main__":
    main()
