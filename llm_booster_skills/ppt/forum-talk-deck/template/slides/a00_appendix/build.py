"""a00_appendix — appendix divider: a quiet two-column index of the backup (Bn) and appendix (An) pages.

The main talk ends on the summary; everything after this page is for Q&A. Left: the detailed versions of the
optimization pages (relabelled "BACKUP Bn" by merge.py), tagged in their family colour. Right: appendix pages in
groups (how it works under the hood / how to deploy it). Keep the tags in step with merge.py's BACKUP map.

    python3 build.py        # builds a00_appendix.pptx and renders a00_appendix_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "a00_appendix"
BACKUP = [  # (tag, title, family) in talk order
    ("B1", "Sharding in detail: token by token", "memory"),
    ("B2", "Scheduling in detail", "scheduling"),
    ("B3", "Kernel fusion in detail", "compute"),
]
GROUPS = [
    ("UNDER THE HOOD", [("A1", "Benchmark walkthrough"), ("A2", "Request timeline")]),
    ("DEPLOY IT YOURSELF", [("A3", "Diagnostic guide"), ("A4", "Exact recipe settings")]),
]


def build(prs):
    s = add_slide(prs, eyebrow="APPENDIX / CONTENTS", title="The main talk ends here; these pages back up Q&A",
                  page="9")
    backdrop(s)
    lx, rx = MARGIN_X, MARGIN_X + 6.75
    y0, row = 1.78, 0.42

    def head(x, y, label):
        text(s, x, y, 5.0, 0.3, label, size=SIZE_LABEL, color=DIM, bold=True)
        line(s, x, y + 0.36, x + 5.0, y + 0.36, color=LINE, width=0.75)

    def item(x, y, tag, title, ink):
        text(s, x, y, 0.72, row, tag, size=SIZE_SMALL, color=ink, bold=True, anchor="m")
        text(s, x + 0.72, y, 4.3, row, title, size=SIZE_SMALL + 1, color=TEXT, anchor="m")

    head(lx, y0, "OPTIMIZATIONS IN DETAIL")
    for i, (tag, title, fam) in enumerate(BACKUP):
        item(lx, y0 + 0.5 + i * row, tag, title, SECTION_TONE[fam][2])
    y = y0
    for label, items in GROUPS:
        head(rx, y, label)
        for i, (tag, title) in enumerate(items):
            item(rx, y + 0.5 + i * row, tag, title, SOFT_SLATE[2])
        y += 0.5 + len(items) * row + 0.55

    notes(s, (
        "主讲部分到此结束，后面不是新的结论，而是给 Q&A 和工程细节准备的备查页。"
        "左栏 B 页是每个优化的详细版（主讲里每个优化只有一张原理图），颜色和章节一致；"
        "右栏 A 页讲机制和部署：基准走读、请求时间线、排查表、精确参数。有人问到时直接跳到对应页。\n\n"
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
