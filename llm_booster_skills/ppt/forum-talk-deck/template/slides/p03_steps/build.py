"""p03_steps — click-stepped build: one step per click, drawn with native shapes.

Each step (call block, tool block, its context bar) is one group; step 1 shows on entry and every click fades in
the next. Prefer this to a looping GIF: the speaker sets the pace and can stop on a step to talk about it, and
the PDF / thumbnail still shows the whole picture (every step drawn).

Colours: CYAN = model compute, AMBER = tool time and new tokens, HIST_BAR = history re-sent with every call.

    python3 build.py        # builds p03_steps.pptx and renders p03_steps_p1.png
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p03_steps"
STEPS = [("Model call 1", "read file"), ("Model call 2", "run tests"), ("Model call 3", "edit code"),
         ("Model call 4", None)]
GAP = 0.25
CW = (CONTENT_W - 3 * GAP) / 4
BAR_X = MARGIN_X + 1.70
FIRST, EACH = 1.6, 1.0               # context units: first prompt, then what each tool call adds
U = 8.0 / (FIRST + EACH * (len(STEPS) - 1))


def build(prs):
    s = add_slide(prs, eyebrow="1 · WORKLOAD / ONE SESSION", title="Context grows with every step, one click at a time",
                  subtitle="Each model call re-sends the history and adds a few new tokens", page="3")
    cf, cb, ci = SOFT_BLUE
    af, ab, ai = SOFT_AMBER
    groups = []
    for i, (call, tool) in enumerate(STEPS):
        x = MARGIN_X + i * (CW + GAP)
        g = [text(s, x, 2.10, CW, 0.26, "STEP %d" % (i + 1), size=SIZE_LABEL, color=DIM, bold=True, align="c")]
        g.append(box(s, x, 2.42, CW, 0.62, fill=cf, line=cb, line_w=1.25, radius=0.08, txt=call, size=SIZE_BODY,
                     color=ci, bold=True))
        if tool:
            g.append(arrow(s, x + CW / 2, 3.08, x + CW / 2, 3.38, color=ARROW))
            g.append(box(s, x + 0.3, 3.42, CW - 0.6, 0.50, fill=af, line=ab, line_w=1.0, radius=0.08,
                         txt="tool: " + tool, size=SIZE_SMALL, color=ai, bold=True))
        # context bar of this call: history (re-sent) + new tokens
        y = 4.42 + i * 0.46
        hist = 0 if i == 0 else FIRST + EACH * (i - 1)
        new = FIRST if i == 0 else EACH
        g.append(text(s, MARGIN_X, y, 1.55, 0.34, "Call %d input" % (i + 1), size=SIZE_SMALL, color=MUTED,
                      align="r", anchor="m"))
        if hist:
            g.append(box(s, BAR_X, y, hist * U, 0.34, fill=HIST_BAR, radius=0.04))
        g.append(box(s, BAR_X + hist * U, y, new * U, 0.34, fill=NEW_BAR, radius=0.04))
        groups.append(group(s, g, name="step%d" % (i + 1)))

    # legend
    ly = 6.36
    box(s, BAR_X, ly + 0.05, 0.30, 0.18, fill=HIST_BAR, radius=0.03)
    text(s, BAR_X + 0.40, ly, 2.4, 0.28, "history, re-sent every call", size=SIZE_LABEL, color=MUTED, anchor="m")
    box(s, BAR_X + 3.1, ly + 0.05, 0.30, 0.18, fill=NEW_BAR, radius=0.03)
    text(s, BAR_X + 3.5, ly, 2.4, 0.28, "new tokens to prefill", size=SIZE_LABEL, color=MUTED, anchor="m")

    click_fade(s, groups[1:])
    source_line(s, "Illustrative session; bar lengths are not to scale. Replace with a trace from a public dataset.")
    notes(s, (
        "这一页一步一步点出来：每点一次出现一轮。先看第一轮，模型读到任务，决定调用工具读文件；"
        "工具返回后进入第二轮，这时输入里包含了上一轮的全部历史，再加上工具输出这一小段新内容。"
        "下面的条形图把这件事画出来：灰色是每次都要重发的历史，琥珀色是真正新增、需要 prefill 的 token。"
        "讲到第四轮时点明：历史越来越长，新内容只占一小段，这就是后面前缀复用要解决的问题。\n\n"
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
