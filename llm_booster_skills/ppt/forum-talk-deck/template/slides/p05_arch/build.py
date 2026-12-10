"""p05_arch — the serving stack as a layered architecture diagram; opens the optimization chapter.

Rows: engine, libraries, platform (ROCm), hardware. Engine and library rows split community open source (left) from
AMD (right) with a dashed divider. Only the boxes the talk covers are lit (name + one role line + family chips on
the top edge); the rest are dimmed, name only, so the audience sees the whole stack but knows where to look.
All box text is centred. The AMD GPU row is the one hero element: a lit box with a thin red stripe, never a red fill.

Placeholders: replace "Your engine" / "KV offload library" and the role lines with your own parts.

    python3 build.py        # builds p05_arch.pptx and renders p05_arch_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p05_arch"

# block grid: two halves (community | AMD) of two columns each; full-width rows stick out by OUT on each side
OUT = 0.12
GX0, GX1 = 2.74, MARGIN_X + CONTENT_W - OUT
G, HG = 0.16, 0.44            # gap inside a half, gap between the halves (the dashed divider sits in it)
Q = (GX1 - GX0 - 2 * G - HG) / 4
MID = GX0 + 2 * Q + G + HG / 2


def span(i, j):
    """x, w of grid columns i..j (0, 1 = community half; 2, 3 = AMD half)."""
    def x0(k):
        return GX0 + k * (Q + G) + (HG - G if k >= 2 else 0)
    return x0(i), x0(j) + Q - x0(i)


def lit(s, x, y, w, h, name, role, families):
    """A box this talk covers: name + one role line, centred; family chips centred on the top edge."""
    lit_box(s, x, y, w, h)
    text(s, x + 0.15, y + 0.08, w - 0.3, h - 0.08, [[{"t": name, "size": 18, "bold": True, "color": TEXT}],
                                                     [{"t": role, "size": SIZE_SMALL, "color": MUTED}]],
         align="c", anchor="m", line_spacing=0.95, wrap=False)
    family_chips(s, x + w / 2, y, families)


def dim(s, x, y, w, h, name):
    """A box not covered today: dark, name only."""
    dim_box(s, x, y, w, h)
    text(s, x + 0.15, y, w - 0.3, h, name, size=16, color=DIM, bold=True, align="c", anchor="m", wrap=False)


def row_label(s, y, h, label):
    text(s, MARGIN_X, y, GX0 - OUT - 0.22 - MARGIN_X, h, label, size=SIZE_LABEL, color=DIM, bold=True,
         align="r", anchor="m", wrap=False)


def build(prs):
    s = add_slide(prs, eyebrow="3 · OPTIMIZATIONS / ARCHITECTURE", title="Where the optimizations live",
                  subtitle="Everything in this chapter is in the lit boxes; the dim ones are context", page="5")
    FX0, FX1 = GX0 - OUT, GX1 + OUT

    # family legend in the tracker spot (top right), all on: the colour code for the whole chapter
    lx = MARGIN_X + CONTENT_W - len(SECTIONS) * 1.12 - (len(SECTIONS) - 1) * 0.08
    for name, _ in SECTIONS:
        fill, border, ink = SECTION_TONE[name.lower()]
        pill(s, lx, 0.26, 1.12, 0.27, name, fill=fill, color=ink, size=SIZE_FOOT, line=border)
        lx += 1.20

    yc = 2.04
    for (i, j), label in [((0, 1), "COMMUNITY OPEN SOURCE"), ((2, 3), "AMD · ALSO OPEN SOURCE")]:
        x, w = span(i, j)
        text(s, x, yc, w, 0.24, label, size=SIZE_LABEL, color=MUTED, bold=True, align="c", anchor="m", wrap=False)

    ye, he = 2.46, 0.80
    row_label(s, ye, he, "ENGINE")
    for (i, j), name in [((0, 0), "vLLM"), ((1, 1), "SGLang")]:
        x, w = span(i, j)
        dim(s, x, ye, w, he, name)
    x, w = span(2, 3)
    lit(s, x, ye, w, he, "Your engine", "Scheduler, memory manager, fused kernels", ("Memory", "Scheduling", "Compute"))

    yl, hl = 3.50, 0.80
    row_label(s, yl, hl, "LIBRARIES")
    x, w = span(0, 0)
    lit(s, x, yl, w, hl, "KV offload lib", "KV to host DRAM", ("Memory",))
    for (i, j), name in [((1, 1), "Other KV store"), ((2, 2), "Kernel library"), ((3, 3), "Comm library")]:
        x, w = span(i, j)
        dim(s, x, yl, w, hl, name)
    line(s, MID, yc + 0.02, MID, yl + hl + 0.06, color=LINE, width=1.25, dash=True)

    yr, hr = 4.54, 0.52
    row_label(s, yr, hr, "PLATFORM")
    box(s, FX0, yr, FX1 - FX0, hr, fill=PANEL, line=LINE, line_w=1.0, radius=0.07,
        txt="ROCm", size=18, color=TEXT, bold=True)

    yh, hh = 5.28, 0.80
    row_label(s, yh, hh, "HARDWARE")
    x, w = span(0, 0)
    dim(s, x, yh, w, hh, "Host CPU DRAM")
    x, w = span(1, 3)
    lit_box(s, x, yh, w, hh)
    accent_stripe(s, x, yh, hh)
    text(s, x + 0.26, yh, w - 0.52, hh, [[{"t": "AMD Instinct GPUs", "size": 20, "bold": True, "color": TEXT},
                                         {"t": "     MI300X  ·  MI325X  ·  MI355X", "size": 16, "color": TEXT}],
                                        [{"t": "Results in this talk: 8× <GPU>", "size": SIZE_SMALL,
                                          "color": MUTED}]],
         align="c", anchor="m", line_spacing=1.0, wrap=False)
    ys, hs = 6.28, 0.56
    row_label(s, ys, hs, "STORAGE")
    x, w = span(0, 0)
    dim(s, x, ys, w, hs, "NVMe SSD")

    source_line(s, "Logical view, not a call graph. Component names and roles from each project's public docs.")
    notes(s, (
        "从这一页开始讲具体的优化。这是服务栈的逻辑分工图，重点只有一个：今天讲的优化都在亮起来的框里；"
        "其余的框变暗，只是今天不展开，不是不重要。框上的彩色标签和右上角的图例、后面每一页的进度标签一致。"
        "上面两层左右分开：左边是社区开源生态，右边是 AMD 的部分。ROCm 是所有引擎共用的平台；"
        "最下面是硬件，今天的结果都在哪款 GPU 上测、用几张卡，在这里说一句。细节（各组件的作用、存储分级）放在讲稿里，不上页面。\n\n"
        "Sources:\n"
        "https://github.com/ROCm\n"
        "https://github.com/vllm-project/vllm\n"
        "https://github.com/sgl-project/sglang\n"
        "https://www.amd.com/en/products/accelerators/instinct.html"
    ))
    return s


if __name__ == "__main__":
    prs = new_deck()
    build(prs)
    out = os.path.join(HERE, ID + ".pptx")
    prs.save(out)
    dpi = sys.argv[1] if len(sys.argv) > 1 else "110"
    subprocess.run(["bash", os.path.join(ROOT, "kit", "render.sh"), out, dpi], check=True)
