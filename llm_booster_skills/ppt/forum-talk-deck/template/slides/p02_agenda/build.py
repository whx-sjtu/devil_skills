"""p02_agenda — agenda: four numbered rows, one icon and one line each.

The optimization row names the families in their own colours, so the audience meets the colour code here
and sees it again on the roadmap, the tracker and the summary.

    python3 build.py        # builds p02_agenda.pptx and renders p02_agenda_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p02_agenda"
SEP = {"t": "  ·  ", "color": DIM, "bold": False}
ITEMS = [
    ("01", "git-fork", [{"t": "What the workload looks like"}]),
    ("02", "hourglass", [{"t": "Why it is hard to serve"}]),
    ("03", "wrench", [{"t": "How the engine optimizes it"}, {"t": "   "},
                      {"t": "memory", "color": GREEN, "bold": False}, SEP,
                      {"t": "scheduling", "color": AMBER, "bold": False}, SEP,
                      {"t": "compute", "color": CYAN, "bold": False}]),
    ("04", "gauge", [{"t": "Performance preview"}]),
]


def build(prs):
    s = add_slide(prs, eyebrow="Agenda", title="From workload to performance in four steps", page="2")

    y0, h, gap = 1.72, 1.08, 0.22
    x0, w = MARGIN_X, CONTENT_W
    num_x, num_w = x0 + 0.34, 0.8
    ic_box = 0.62
    ic_x = x0 + 1.22
    tx = ic_x + ic_box + 0.40
    for i, (num, ic, runs) in enumerate(ITEMS):
        y = y0 + i * (h + gap)
        box(s, x0, y, w, h, fill=PANEL, radius=0.12)
        text(s, num_x, y, num_w, h, num, size=28, color=CYAN, bold=True, anchor="m")
        box(s, ic_x, y + (h - ic_box) / 2, ic_box, ic_box, fill=mix(CYAN, PANEL, 0.14), radius=0.12)
        icon(s, ic, ic_x + 0.14, y + (h - ic_box) / 2 + 0.14, size=ic_box - 0.28, color=CYAN)
        text(s, tx, y, x0 + w - tx - 0.15, h, [runs], size=24, color=TEXT, bold=True, anchor="m", wrap=False)

    notes(s, (
        "整场分四部分。第一部分先看负载长什么样；第二部分讲为什么难服务；"
        "第三部分是引擎的优化，按三类展开，颜色在后面的章节里保持一致：绿色是内存，琥珀色是调度，青色是计算；"
        "最后是性能预览，说明数据来自哪个公开基准，精确的部署参数放在附录。\n\n"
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
