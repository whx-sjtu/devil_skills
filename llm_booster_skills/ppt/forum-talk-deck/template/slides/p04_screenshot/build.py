"""p04_screenshot — the real artifact as people see it (a public dashboard), plus three cards that say what to read.

Use a screenshot only when the artifact itself is the point (a leaderboard, a timeline view); everything else is
drawn natively. capture.py grabs the page; this builder crops it by the CSS boxes in assets/boxes.json × DSF,
draws a thin border, and puts the source URL and capture date in the source line. Without a capture it draws a
placeholder, so the deck still merges.

    python3 capture.py      # assets/shot_full.png + assets/boxes.json (public pages only)
    python3 build.py        # builds p04_screenshot.pptx and renders p04_screenshot_p1.png
"""
import json
import os
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p04_screenshot"
FULL = os.path.join(HERE, "assets", "shot_full.png")
BOXES = os.path.join(HERE, "assets", "boxes.json")
PAD = (24, 64, 24, 40)          # CSS px kept around the plot: left, top (chart title), right, bottom (x label)
IMG_Y, IMG_H = 2.02, 4.84

CARDS = [
    (SOFT_GREEN, "WHAT IT IS", "A public benchmark", "Who runs it, what it measures, how often it updates"),
    (SOFT_BLUE, "HOW TO READ IT", "One curve per system", "x: speed per user · y: throughput or cost · up-right wins"),
    (SOFT_AMBER, "WHY IT MATTERS", "Everyone quotes it", "Every point links to a public run, so results can be checked"),
]


def screenshot():
    """Crop the capture around the plot; returns (png, width / height) or None when there is no capture yet."""
    if not (os.path.exists(FULL) and os.path.exists(BOXES)):
        return None
    meta = json.load(open(BOXES))
    x, y, w, h = meta["boxes"]["plot"]
    css = (x - PAD[0], y - PAD[1], x + w + PAD[2], y + h + PAD[3])
    out = os.path.join(HERE, "assets", "shot.png")
    Image.open(FULL).convert("RGB").crop(tuple(round(v * meta["dsf"]) for v in css)).save(out)
    return out, (css[2] - css[0]) / (css[3] - css[1])


def build(prs):
    s = add_slide(prs, eyebrow="2 · CHALLENGES / BENCHMARK",
                  title="Show the real artifact when the artifact is the point",
                  subtitle="Live dashboard, cropped by CSS box: one curve per chip + framework", page="4")

    shot = screenshot()
    if shot:
        png, aspect = shot
        iw = min(IMG_H * aspect, 7.6)
        s.shapes.add_picture(png, Inches(MARGIN_X), Inches(IMG_Y), width=Inches(iw))
        box(s, MARGIN_X, IMG_Y, iw, iw / aspect, fill=None, line=LINE, line_w=1.0, radius=0.02)
    else:
        iw = 7.4
        box(s, MARGIN_X, IMG_Y, iw, IMG_H, fill=PANEL, line=LINE, line_w=1.0, radius=0.04,
            txt=[[{"t": "Screenshot goes here", "size": SIZE_BODY, "color": MUTED, "bold": True}],
                 [{"t": "python3 capture.py <public URL>", "size": SIZE_SMALL, "color": DIM}]])

    cx = MARGIN_X + iw + 0.30
    cw = MARGIN_X + CONTENT_W - cx
    gap = 0.14
    ch = (IMG_H - 2 * gap) / 3
    for i, (tone, label, head, body) in enumerate(CARDS):
        y = IMG_Y + i * (ch + gap)
        fill, border, ink = tone
        box(s, cx, y, cw, ch, fill=fill, line=border, line_w=1.0, radius=0.06)
        text(s, cx + 0.2, y + 0.14, cw - 0.4, 0.24, label, size=SIZE_LABEL, color=ink, bold=True)
        text(s, cx + 0.2, y + 0.40, cw - 0.4, 0.34, head, size=SIZE_BODY, color=TEXT, bold=True, wrap=False)
        text(s, cx + 0.2, y + 0.80, cw - 0.4, ch - 0.88, body, size=SIZE_SMALL, color=MUTED, line_spacing=1.0)

    source_line(s, "Screenshot: <public URL>, <capture date>; series ticked: <which>. Cards: the site's own About page.")
    notes(s, (
        "这一页介绍业界用来衡量的公开榜单，截图是网站原样，只勾选了需要的曲线、关掉了弹窗和装饰。"
        "先说这是什么、谁在维护；再教听众怎么读图：每条曲线是一种芯片加服务框架，每个点是一个并发档位，越往右上越好；"
        "最后说为什么大家都引用它。这一页只介绍榜单，不比较曲线高低，结果放到后面的性能页。"
        "下一页用一句话过渡到具体的问题。\n\n"
        "Sources:\n"
        "https://inferencex.semianalysis.com/inference/kimi-k3\n"
        "https://inferencex.semianalysis.com/about"
    ))
    return s


if __name__ == "__main__":
    prs = new_deck()
    build(prs)
    out = os.path.join(HERE, ID + ".pptx")
    prs.save(out)
    dpi = sys.argv[1] if len(sys.argv) > 1 else "110"
    subprocess.run(["bash", os.path.join(ROOT, "kit", "render.sh"), out, dpi], check=True)
