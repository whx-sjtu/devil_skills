"""p08_summary — the whole talk on one page: challenge -> method (one family each) -> measured result, then thanks.

Three columns, each read top to bottom: the problem (neutral card), the family that answers it (tinted card in
the chapter colour: icon, principle, technique names, ONE number already shown earlier), the result bar across all
three. The last row is "Thank you · Q&A" plus credits; links go in the source line as plain text (clickable in
slide show). No QR codes. Swirl backdrop as on the cover. Every number here must appear earlier in the deck.

    python3 build.py        # builds p08_summary.pptx and renders p08_summary_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p08_summary"
PROBLEMS = [  # (eyebrow, headline, detail)
    ("CHALLENGE 1", "Every call re-sends its history", "Detail line with the number from p3"),
    ("CHALLENGE 2", "Load arrives in bursts", "Detail line with the number from p4"),
    ("SMALL BATCHES", "Step latency sets user speed", "Detail line"),
]
FAMILIES = [  # (family, icon, tone, principle, techniques, (value, caption line 1, caption line 2))
    ("MEMORY", "database", SOFT_GREEN, "Reuse compatible history", "Technique A · Technique B",
     ("NN%", "placeholder", "number from p6")),
    ("SCHEDULING", "clock", SOFT_AMBER, "Decide who waits", "Technique C",
     ("−NN%", "placeholder", "number")),
    ("COMPUTE", "zap", SOFT_BLUE, "Make every step cheaper", "Technique D",
     ("−NN%", "placeholder", "number")),
]
RESULT = [("NNk", "tok/s/chip at C64"), ("NNN", "tok/s/user at C1")]
LINKS = [("Recipe: <recipe H1> (github.com/ROCm/...)", "https://github.com/ROCm"),
         ("  ·  Results: <benchmark page>", None)]

GAP = 0.28
COL_W = (CONTENT_W - 2 * GAP) / 3
PAD = 0.26
PROB_Y, PROB_H = 1.92, 1.06
FAM_Y, FAM_H = 3.24, 2.24
RES_Y, RES_H = 5.72, 0.78
THANKS_Y = 6.58


def build(prs):
    s = add_slide(prs, eyebrow="SUMMARY / Q&A", title="From workload to result on one page",
                  subtitle="Two challenges, three families of techniques, one measured result", page="8")
    backdrop(s)
    iw = COL_W - 2 * PAD

    for i, ((eb, head, detail), (fam, ic, tone, principle, tech, (val, cap1, cap2))) in \
            enumerate(zip(PROBLEMS, FAMILIES)):
        fill, border, ink = tone
        x = MARGIN_X + i * (COL_W + GAP)
        box(s, x, PROB_Y, COL_W, PROB_H, fill=PANEL, line=LINE, line_w=0.75, radius=0.08)
        text(s, x + PAD, PROB_Y + 0.14, iw, 0.24, eb, size=SIZE_LABEL, color=DIM, bold=True)
        text(s, x + PAD, PROB_Y + 0.38, iw, 0.32, head, size=16, color=TEXT, bold=True)
        text(s, x + PAD, PROB_Y + 0.70, iw, 0.26, detail, size=SIZE_SMALL, color=MUTED)
        arrow(s, x + COL_W / 2, PROB_Y + PROB_H + 0.03, x + COL_W / 2, FAM_Y - 0.03, color=ARROW)

        box(s, x, FAM_Y, COL_W, FAM_H, fill=fill, line=border, line_w=1.0, radius=0.08)
        icon(s, ic, x + PAD, FAM_Y + 0.19, size=0.28, color=ink)
        text(s, x + PAD + 0.40, FAM_Y + 0.19, iw - 0.40, 0.28, fam, size=SIZE_LABEL, color=ink, bold=True, anchor="m")
        text(s, x + PAD, FAM_Y + 0.58, iw, 0.36, principle, size=SIZE_BODY, color=TEXT, bold=True)
        text(s, x + PAD, FAM_Y + 0.96, iw, 0.28, tech, size=SIZE_SMALL, color=ink)
        line(s, x + PAD, FAM_Y + 1.40, x + COL_W - PAD, FAM_Y + 1.40, color=border, width=0.75)
        text(s, x + PAD, FAM_Y + 1.50, 1.5, 0.62, val, size=32, color=ink, bold=True, anchor="m", wrap=False)
        text(s, x + PAD + 1.66, FAM_Y + 1.50, iw - 1.66, 0.62, [cap1, cap2], size=SIZE_SMALL, color=MUTED,
             anchor="m", line_spacing=1.0)
        arrow(s, x + COL_W / 2, FAM_Y + FAM_H + 0.03, x + COL_W / 2, RES_Y - 0.03, color=ARROW)

    box(s, MARGIN_X, RES_Y, CONTENT_W, RES_H, fill=PANEL, line=LINE, line_w=0.75, radius=0.08)
    text(s, MARGIN_X + PAD, RES_Y + 0.13, 3.2, 0.24, "RESULT", size=SIZE_LABEL, color=DIM, bold=True)
    text(s, MARGIN_X + PAD, RES_Y + 0.38, COL_W - PAD, 0.28, "<benchmark> · <GPU> + <engine>", size=SIZE_SMALL,
         color=MUTED, wrap=False)
    for k, (val, cap) in enumerate(RESULT, 1):
        x = MARGIN_X + k * (COL_W + GAP) + PAD
        text(s, x, RES_Y, 1.3, RES_H, val, size=30, color=TEXT, bold=True, anchor="m", wrap=False)
        text(s, x + 1.44, RES_Y, 2.4, RES_H, cap, size=SIZE_SMALL, color=MUTED, anchor="m")

    text(s, MARGIN_X, THANKS_Y, CONTENT_W, 0.32,
         [[{"t": "Thank you  ·  Q&A", "size": SIZE_BODY, "color": TEXT, "bold": True},
           {"t": "      Special thanks to <teams>", "size": SIZE_SMALL, "color": MUTED}]], anchor="m")

    x = MARGIN_X
    for txt, url in LINKS:
        w = len(txt) * SIZE_FOOT * 0.0068 + 0.04         # rough Arial width: ~0.0068 in per pt per char
        tb = text(s, x, SOURCE_Y, w, 0.24, txt, size=SIZE_FOOT, color=DIM, wrap=False)
        if url:
            tb.click_action.hyperlink.address = url
        x += w

    notes(s, (
        "最后一页把整场串起来：上面一行是问题，中间是三类方法，每类只放一个前面已经出现过的数字，底部是实测结果。"
        "按列讲：挑战一对应内存，挑战二对应调度，小批量对应计算，每列一句话加一个数字。"
        "说明三列的数字来自各自的测量，不能相加；结果来自哪个公开基准、哪次运行。"
        "最后致谢，这一页在 Q&A 期间一直停着，附录页按需翻看。\n\n"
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
