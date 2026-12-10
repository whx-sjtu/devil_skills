"""b01_detail — a backup page: the detailed, token-level version of a principle page, kept for Q&A.

Built like any content page, with the chapter eyebrow ("3 · OPTIMIZATIONS / ..."); merge.py relabels the eyebrow
to "BACKUP B1 · ..." when the directory is in its BACKUP map, so a page can move between the main talk and the
backup without edits. Detail pages may be denser than principle pages, but keep the 18 pt body / 12 pt label floor.

Here: which GPU holds which token when the cache is split N ways (token t on GPU t mod N), and the steps the split
adds to every decode step, with the cross-GPU ones in amber.

    python3 build.py        # builds b01_detail.pptx and renders b01_detail_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "b01_detail"
N, T = 4, 12                        # GPUs, tokens drawn
STEPS = [
    (SOFT_AMBER, "1  Gather queries", "every GPU gets all query heads"),
    (SOFT_SLATE, "2  Local attention", "each GPU, only over its own tokens"),
    (SOFT_AMBER, "3  Merge outputs", "weighted by each part's log-sum-exp"),
]


def build(prs):
    s = add_slide(prs, eyebrow="3 · OPTIMIZATIONS / MEMORY: SHARDING",
                  title="Token t lives on GPU t mod N",
                  subtitle="The split cache, token by token, and the three steps it adds to every decode step", page="10")
    tracker(s, "Memory")
    fill, border, ink = SOFT_GREEN

    # token grid: one row per GPU, one column per token position; a token is stored on exactly one GPU
    gx, gy = MARGIN_X + 1.30, 2.30
    cw, chh, g = 0.66, 0.46, 0.08
    for t in range(T):
        text(s, gx + t * (cw + g), gy - 0.34, cw, 0.28, "t%d" % t, size=SIZE_LABEL, color=DIM, align="c")
    for r in range(N):
        y = gy + r * (chh + g)
        text(s, MARGIN_X, y, 1.15, chh, "GPU%d" % r, size=SIZE_SMALL, color=MUTED, bold=True, align="r", anchor="m")
        for t in range(T):
            x = gx + t * (cw + g)
            mine = t % N == r
            box(s, x, y, cw, chh, fill=fill if mine else PANEL, line=border if mine else LINE,
                line_w=1.0 if mine else 0.5, radius=0.05, txt="KV" if mine else None, size=SIZE_LABEL, color=ink,
                bold=True, pad=0)
    gy1 = gy + N * (chh + g)
    text(s, gx, gy1 + 0.04, T * (cw + g), 0.30, "each GPU stores 1/%d of the tokens; the rest of its memory is free" % N,
         size=SIZE_SMALL, color=MUTED)

    # the steps the split adds to every decode step
    ys = gy1 + 0.70
    text(s, MARGIN_X, ys, 6.0, 0.28, "EVERY DECODE STEP", size=SIZE_LABEL, color=DIM, bold=True)
    bw, ga, bh = (CONTENT_W - 2 * 0.40) / 3, 0.40, 1.00
    for i, ((f, b, k), head, sub) in enumerate(STEPS):
        x = MARGIN_X + i * (bw + ga)
        box(s, x, ys + 0.40, bw, bh, fill=f, line=b, line_w=1.0, radius=0.06)
        text(s, x + 0.2, ys + 0.52, bw - 0.4, 0.34, head, size=SIZE_BODY, color=k, bold=True)
        text(s, x + 0.2, ys + 0.90, bw - 0.4, 0.40, sub, size=SIZE_SMALL, color=MUTED)
        if i:
            arrow(s, x - ga + 0.06, ys + 0.40 + bh / 2, x - 0.06, ys + 0.40 + bh / 2, color=ARROW, width=1.5)

    source_line(s, "Schematic. Amber = a step that crosses GPUs. Mechanism as described in the public docs of the technique.")
    notes(s, (
        "这是第 6 页的详细版，Q&A 时用。上面的网格每一行是一张卡，每一列是一个 token 位置：第 t 个 token 只放在第 t mod N 张卡上，"
        "所以每张卡只存 1/N。下面三步是切分之后每个 decode step 多出来的工作：先把 query 收集到每张卡，"
        "每张卡只对自己的 token 算 attention，最后按 log-sum-exp 把各部分合成正确结果；第 1 和第 3 步跨卡（琥珀色），"
        "这就是低并发时不开它的原因。\n\n"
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
