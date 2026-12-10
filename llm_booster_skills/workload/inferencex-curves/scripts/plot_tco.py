#!/usr/bin/env python3
"""InferenceX-style TCO chart: tokens per $1 vs interactivity, from the same
series JSON the throughput charts use.

    tokens/$ = total_tput_tps * 3600 / (gpus * $/chip/hr)
             = tput_per_chip   * 3600 / $/chip/hr        (the GPU count cancels)

so each series only needs its own rental rate ("tco_rate", $/chip/hr) -- the y
values are derived here rather than precomputed upstream, which is what stops the
two sides of a comparison from being priced differently by accident.

Every series is Pareto-reduced, and every series is plotted against the SAME x
metric (`x_key`). Mixing p90_intvty for one series with p90_e2e_norm for another
silently shifts curves sideways; this script cannot express that mistake.

Usage:
    plot_tco.py --config chart.json [--out-dir DIR] [--dry-run]
"""

import argparse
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


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plot_curves import THEME, load_config, load_data, pareto  # noqa: E402


def series_points(data, spec, cfg):
    """Pareto-reduced (x, tokens-per-$ in millions, conc) for one series."""
    rows = data.get(spec["key"])
    if not rows:
        return []
    xkey = cfg["tco"].get("x_key", "p90_intvty")
    rate = spec.get("tco_rate", cfg["tco"].get("default_rate"))
    if rate is None:
        sys.exit(f"series {spec['key']!r}: no tco_rate and no tco.default_rate")
    pts = []
    for r in rows:
        x, tput = r.get(xkey), r.get(cfg.get("y_key", "tput_per_chip"))
        if not x or not tput:
            continue
        pts.append((x, tput * 3600.0 / rate / 1e6, r.get("conc")))
    return pareto(pts, cfg["tco"].get("x_better", "higher"))


def draw(data, cfg, out_dir):
    plt, pe = _mpl()
    tco = cfg["tco"]
    theme = dict(THEME, **cfg.get("theme", {}))
    fig, ax = plt.subplots(
        figsize=tuple(cfg.get("figsize", [13, 7.6])), dpi=cfg.get("dpi", 170)
    )
    fig.patch.set_facecolor(theme["surface"])
    ax.set_facecolor(theme["panel"])

    xmax = 0
    drawn = []
    for spec in cfg["series"]:
        pts = series_points(data, spec, cfg)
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

    ymax = tco.get("y_max") or max(p[1] for _, pts in drawn for p in pts) * 1.12

    # Same anchoring rule as plot_curves: put each label where its own curve is
    # furthest from every other curve. A per-series "tco_label_anchor"
    # [index, dx, dy] overrides it when a deck needs hand placement.
    def norm(pt):
        return (pt[0] / (xmax * 1.06), pt[1] / ymax)

    for spec, pts in drawn:
        anchor = spec.get("tco_label_anchor")
        if anchor:
            idx, dx, dy = anchor
            lx, ly = pts[idx][0], pts[idx][1]
        else:
            others = [q for s2, ps in drawn if s2["key"] != spec["key"] for q in ps]
            best, best_d = pts[0], -1.0
            for cand in pts:
                cx, cy = norm(cand)
                d = (
                    min(
                        ((cx - ox) ** 2 + (cy - oy) ** 2) ** 0.5
                        for ox, oy in (norm(o) for o in others)
                    )
                    if others
                    else 1.0
                )
                if d > best_d:
                    best, best_d = cand, d
            lx, ly = best[0], best[1]
            dx, dy = 0, (16 if ly > ymax * 0.44 else -22)
        # A label anchored near the right edge would render off the canvas, so
        # flip it to the inside instead of clipping it.
        ha = "right" if lx > xmax * 0.80 else "left"
        ax.annotate(
            esc(spec["label"]),
            (lx, ly),
            textcoords="offset points",
            xytext=(dx, dy),
            ha=ha,
            color=spec["color"],
            fontsize=10,
            fontweight="bold",
            zorder=7,
            path_effects=[pe.withStroke(linewidth=3, foreground=theme["panel"])],
        )

    ax.set_xlabel(
        esc(tco.get("xlabel", "P90 Interactivity (tok/s/user)")),
        color=theme["ink_muted"],
        fontsize=11,
        labelpad=9,
    )
    ax.set_ylabel(
        esc(tco.get("ylabel", "Total Tokens per $1 TCO (tok/$)")),
        color=theme["ink_muted"],
        fontsize=11,
        labelpad=9,
    )
    ax.set_title(
        esc(tco["title"]),
        color=theme["ink"],
        fontsize=14.5,
        fontweight="bold",
        loc="left",
        pad=34,
    )
    # One entry per distinct (platform, rate): three MI355X series priced the
    # same would otherwise print "MI355X: 1.5" three times in the subtitle.
    seen, pairs = set(), []
    for s in cfg["series"]:
        if not data.get(s["key"]):
            continue
        pair = (s["label"].split(" (")[0], s.get("tco_rate", tco.get("default_rate")))
        if pair not in seen:
            seen.add(pair)
            pairs.append(pair)
    rates = " · ".join(f"{name}: {rate}" for name, rate in pairs)
    note_bits = [f"TCO $/chip/hr — {rates}", "Optimal-only (Pareto) view"]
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
    step = tco.get("y_tick_step", 2)
    ticks = [i * step for i in range(int(ymax / step) + 1)]
    ax.set_yticks(ticks)
    ax.set_yticklabels([f"{v:g}M" for v in ticks])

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

    out = os.path.join(out_dir, tco["out"])
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fig.savefig(out, facecolor=theme["surface"], bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    report(data, cfg)


def report(data, cfg):
    for spec in cfg["series"]:
        pts = series_points(data, spec, cfg)
        if pts:
            print(
                f"    {spec['label']:30} optimal points: {len(pts):>2}"
                f"  peak {max(p[1] for p in pts):.2f}M tok/$"
                f"  @ ${spec.get('tco_rate', cfg['tco'].get('default_rate'))}/chip/hr"
            )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--config", required=True)
    ap.add_argument("--out-dir")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    if "tco" not in cfg:
        sys.exit('config has no "tco" block; see references/config.md')
    data = load_data(cfg)
    out_dir = args.out_dir or os.path.join(cfg["_base"], cfg.get("out_dir", "."))
    if args.dry_run:
        print(
            f"[dry-run] {cfg['tco']['out']}  "
            f"x={cfg['tco'].get('x_key', 'p90_intvty')}"
        )
        report(data, cfg)
    else:
        draw(data, cfg, out_dir)


if __name__ == "__main__":
    main()
