"""p01_cover — cover in the AMD template form: background image, white title block, speaker, AMD logo.

No eyebrow, no footer, no page number, no model / stack line. The title is the talk's name (one line at 48 pt
holds ~24 characters); the subtitle names the workload, the method and the hardware.

    python3 build.py        # builds p01_cover.pptx and renders p01_cover_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p01_cover"
BG_IMG = os.path.join(ROOT, "kit", "bg", "amd_cover_bg.jpg")          # AMD template cover background
LOGO_IMG = os.path.join(ROOT, "kit", "bg", "amd_logo_tagline.png")    # AMD 'together we advance_'

TITLE = "Your Talk Title"
SUBTITLE = ["What you serve, with which engine", "on AMD Instinct GPUs"]
SPEAKER = "Speaker Name"


def build(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])         # no add_slide(): the cover has no footer
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(BG)
    s.shapes.add_picture(BG_IMG, 0, 0, prs.slide_width, prs.slide_height).name = "cover_bg"

    x0 = 0.78                                                # the template's left edge
    text(s, x0, 1.70, 11.0, 0.85, TITLE, size=48, color="FFFFFF", bold=True, wrap=False).name = "title"
    text(s, x0, 2.86, 11.0, 0.95, SUBTITLE, size=24, color="FFFFFF", bold=True, line_spacing=1.0)
    text(s, x0, 4.84, 6.0, 0.4, SPEAKER, size=20, color="FFFFFF", bold=True)
    s.shapes.add_picture(LOGO_IMG, Inches(x0), Inches(5.36), Inches(2.58), Inches(0.73)).name = "amd_logo"

    notes(s, (
        "开场：一句话说题目的意思，再说今天以什么负载、什么模型为例，在什么硬件上用什么引擎来服务。"
        "说清楚衡量的是什么（例如吞吐、每用户速度、缓存复用），不衡量什么。"
        "最后用一句话报整场的几个部分，和下一页的议程对上。\n\n"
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
