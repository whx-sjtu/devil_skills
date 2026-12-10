"""p06_principle — one optimization per slide in the "principle" layout: schematic left, three points + one number right.

The main talk gives each technique exactly one of these pages; the detailed version (token-level view, every
parameter) goes to a backup page (see b01_detail). The tracker pills top right say which family the page is in.

Left: before / after of the same thing in the family's colour (here: the same sessions' KV on 8 GPUs, a full copy
on each vs a 1/8 slice each). Right: what it is, how it works, what it costs; the key number in `stat` must come
from a public measurement or a computation you show in the notes. Placeholder: replace the "−NN%" stat.

    python3 build.py        # builds p06_principle.pptx and renders p06_principle_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p06_principle"
N = 8
X0, X1 = DIAG_X + 0.3, DIAG_X + DIAG_W - 0.3
TG, TH = 0.12, 1.10
TW = (X1 - X0 - (N - 1) * TG) / N
PAD = 0.05
FULL = 0.9


def row_head(s, y, head, ink, sub, outcome, outcome_ink):
    text(s, X0, y, X1 - X0, 0.32, [[{"t": head, "size": SIZE_BODY, "bold": True, "color": ink},
                                    {"t": "   " + sub, "size": SIZE_SMALL, "color": MUTED}]], anchor="b", wrap=False)
    text(s, X0, y, X1 - X0, 0.32, outcome, size=SIZE_SMALL, color=outcome_ink, bold=True, anchor="b", align="r",
         wrap=False)


def columns(s, y, split, labels=False):
    """N columns = the memory on each GPU. Before: a full copy everywhere (copies outlined red).
    After: a 1/N slice at the bottom of each column, the rest free."""
    inner = TH - 2 * PAD
    full = inner * FULL
    fill, border, ink = SOFT_GREEN
    for g in range(N):
        x = X0 + g * (TW + TG)
        if not split:
            dup = g > 0
            box(s, x, y, TW, TH, fill=PANEL_2, line=RED_SOFT if dup else SOFT_SLATE[1], line_w=1.5 if dup else 0.75,
                radius=0.05)
            box(s, x + PAD, y + TH - PAD - full, TW - 2 * PAD, full, fill=HIST_BAR, radius=0.04,
                txt="copy" if dup else "KV", size=SIZE_FOOT, bold=True, pad=0)
        else:
            sl = full / N
            box(s, x, y, TW, TH, fill=PANEL_2, line=border, line_w=0.75, radius=0.05)
            box(s, x + PAD, y + TH - PAD - sl, TW - 2 * PAD, sl, fill=ink, shape=MSO_SHAPE.RECTANGLE)
            text(s, x, y + TH - PAD - sl - 0.24, TW, 0.22, "1/%d" % N, size=SIZE_FOOT, color=ink, bold=True,
                 align="c", wrap=False)
            text(s, x, y + 0.08, TW, 0.26, "free", size=SIZE_FOOT, color=DIM, align="c", wrap=False)
        if labels:
            text(s, x, y + TH + 0.04, TW, 0.22, "GPU%d" % g, size=SIZE_FOOT, color=DIM, align="c", wrap=False)


def build(prs):
    s = add_slide(prs, eyebrow="3 · OPTIMIZATIONS / MEMORY: SHARDING",
                  title="Each GPU keeps a slice of the cache, not a copy",
                  subtitle="One sentence on what the technique changes, in the audience's words", page="6")
    tracker(s, "Memory")
    diagram_panel(s, "Same sessions · cache space on each of %d GPUs" % N)

    ya = 3.02
    row_head(s, ya - 0.38, "Before", TEXT, "a full copy per GPU", "no room left", RED_SOFT)
    columns(s, ya, split=False)
    yb = 4.92
    row_head(s, yb - 0.38, "After", SOFT_GREEN[2], "1/%d per GPU" % N, "room for more sessions", SOFT_GREEN[2])
    columns(s, yb, split=True, labels=True)

    points(s, [
        ("Before: the same data on all GPUs", "Say why it is replicated, in one line"),
        ("After: split it, 1/8 each", "Say how it is split and what the freed memory buys"),
        ("Cost: name it", "What it adds per step, and where the recipe turns it off"),
    ], tone=SOFT_GREEN, stat=("−NN%", "Placeholder: one public or computed number"))

    source_line(s, "Schematic, not to scale. Number: <public source or the computation in the notes>.")
    notes(s, (
        "这一页讲内存类的一个优化，左边画同一批会话在 8 张卡上怎么放：上排每张卡存一整份（红框是副本），"
        "下排每张卡只存 1/8，空出来的显存能放更多会话。右边三点按“是什么、怎么做、代价是什么”讲，"
        "最后报右下角的一个数字，并说明它是实测还是按公开配置算出来的（算式写在这里）。"
        "这是业界已有的技术时要说清楚讲的是集成和使用，不宣称发明；逐 token 的细节在备份页。\n\n"
        "Sources:\n"
        "https://github.com/ROCm"
    ))
    return s


if __name__ == "__main__":
    prs = new_deck()
    build(prs)
    out = os.path.join(HERE, ID + ".pptx")
    prs.save(out)
    dpi = sys.argv[1] if len(sys.argv) > 1 else "110"
    subprocess.run(["bash", os.path.join(ROOT, "kit", "render.sh"), out, dpi], check=True)
