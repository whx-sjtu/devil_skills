"""p07_chart — a result as a native XY chart: our curve in red, the baseline dimmed, labels on the data, no legend.

Native charts stay sharp, editable and searchable; draw a screenshot only when the artifact is the point (p04).
The plot area is placed by a manual layout, so px() / py() map data to slide inches and the direct labels and the
"better" cue land exactly on the points. Right column: three cards, one per regime of the curve.

DATA is a placeholder: replace it with measured points, and put the run / dashboard link in the source line.

    python3 build.py        # builds p07_chart.pptx and renders p07_chart_p1.png
"""
import os
import subprocess
import sys

from pptx.enum.chart import XL_CHART_TYPE, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from style import *  # noqa: E402,F401

ID = "p07_chart"
# PLACEHOLDER shape only: (x = per-user speed, y = throughput per chip in k, concurrency)
DATA = {
    "ours": [(150, 1.6, 1), (110, 4.5, 4), (70, 9.0, 16), (40, 14.0, 48), (25, 16.5, 64)],
    "base": [(120, 1.2, 1), (85, 3.4, 4), (52, 6.5, 16), (30, 9.8, 48), (18, 11.0, 64)],
}
SERIES = [("ours", "Ours · AMD GPU", RED, 3.5, 11), ("base", "Baseline", DIM, 2.0, 8)]

CH_X, CH_Y, CH_W, CH_H = 0.42, 2.02, 7.62, 4.66      # graphic frame
IN_L, IN_R, IN_T, IN_B = 0.62, 0.16, 0.14, 0.44      # plot-area insets inside the frame
X_MAX, Y_MAX = 160.0, 20.0
PX0, PY0 = CH_X + IN_L, CH_Y + IN_T
PW, PH = CH_W - IN_L - IN_R, CH_H - IN_T - IN_B

CARDS = [
    (SOFT_BLUE, "LOW CONCURRENCY", "Step latency sets user speed", "Name the techniques that matter here"),
    (SOFT_AMBER, "MID CONCURRENCY", "Bursts set the tail", "Name the techniques that matter here"),
    (SOFT_GREEN, "HIGH CONCURRENCY", "Memory sets the ceiling", "Name the techniques that matter here"),
]


def px(x):
    return PX0 + PW * x / X_MAX


def py(y):
    return PY0 + PH * (1 - y / Y_MAX)


def _manual_layout(chart):
    """Pin the inner plot area to the IN_* insets (so px / py are exact) and make it transparent."""
    pa = chart._chartSpace.chart.plotArea
    for el in pa.findall(qn("c:layout")):
        pa.remove(el)
    lay = etree.Element(qn("c:layout"))
    ml = etree.SubElement(lay, qn("c:manualLayout"))
    for tag, val in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"),
                     ("x", IN_L / CH_W), ("y", IN_T / CH_H), ("w", PW / CH_W), ("h", PH / CH_H)):
        etree.SubElement(ml, qn("c:" + tag)).set("val", str(val))
    pa.insert(0, lay)
    for el in pa.findall(qn("c:spPr")):
        pa.remove(el)
    sp = etree.SubElement(pa, qn("c:spPr"))
    etree.SubElement(sp, qn("a:noFill"))
    etree.SubElement(etree.SubElement(sp, qn("a:ln")), qn("a:noFill"))


def _fix_chartspace_order(chart):
    """style_chart_text appends c:spPr at the end; the schema wants it right after c:chart (PowerPoint repairs
    the file otherwise)."""
    cs = chart._chartSpace
    sp, ch = cs.find(qn("c:spPr")), cs.find(qn("c:chart"))
    if sp is not None and ch is not None:
        cs.remove(sp)
        ch.addnext(sp)


def add_chart(s):
    cd = XyChartData()
    for key, name, *_ in SERIES:
        ser = cd.add_series(name)
        for x, y, _c in DATA[key]:
            ser.add_data_point(x, y)
    chart = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, Inches(CH_X), Inches(CH_Y), Inches(CH_W),
                               Inches(CH_H), cd).chart
    chart.has_title = False
    chart.has_legend = False
    style_chart_text(chart, size=13, color=MUTED)
    _fix_chartspace_order(chart)
    _manual_layout(chart)
    for ax, mx, unit, fmt in ((chart.category_axis, X_MAX, 40, "0"), (chart.value_axis, Y_MAX, 5, '0"k";-0"k";0')):
        style_axis(ax, color=MUTED, size=13, grid=True, grid_color=LINE, line_color=LINE)
        ax.minimum_scale, ax.maximum_scale, ax.major_unit = 0, mx, unit
        ax.major_tick_mark = ax.minor_tick_mark = XL_TICK_MARK.NONE
        ax.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        ax.tick_labels.number_format = fmt
        ax.tick_labels.number_format_is_linked = False
    chart.value_axis.format.line.fill.background()
    for sr, (_k, _n, color, width, msize) in zip(chart.plots[0].series, SERIES):
        sr.smooth = False
        sr.format.line.color.rgb = rgb(color)
        sr.format.line.width = Pt(width)
        sr.marker.style = XL_MARKER_STYLE.CIRCLE
        sr.marker.size = msize
        sr.marker.format.fill.solid()
        sr.marker.format.fill.fore_color.rgb = rgb(color)
        sr.marker.format.line.color.rgb = rgb(BG)
    return chart


def build(prs):
    s = add_slide(prs, eyebrow="4 · PERFORMANCE / RESULT",
                  title="Up to NNk tok/s/chip: placeholder headline",
                  subtitle="Name the model, the hardware, the engine and the benchmark in one line", page="7")

    text(s, PX0 - 0.55, CH_Y - 0.26, 5.0, 0.28, "Throughput per chip (tok/s/chip)", size=SIZE_SMALL, color=MUTED,
         bold=True)
    text(s, PX0 + PW - 5.0, CH_Y + CH_H - 0.02, 5.0, 0.28, "Per-user speed (tok/s/user)", size=SIZE_SMALL,
         color=MUTED, bold=True, align="r")
    add_chart(s)

    # direct labels instead of a legend: series name near its curve, concurrency next to our points
    text(s, px(62), py(13.2), 2.6, 0.32, SERIES[0][1], size=SIZE_BODY, color=RED_SOFT, bold=True)
    text(s, px(76), py(5.2), 2.0, 0.30, SERIES[1][1], size=SIZE_SMALL, color=DIM, bold=True)
    for x, y, c in DATA["ours"]:
        text(s, px(x) + 0.14, py(y) - 0.38, 0.7, 0.28, "C%d" % c, size=SIZE_SMALL, color=TEXT, bold=True)
    bx, by = px(X_MAX) - 0.18, py(Y_MAX) + 0.12
    arrow(s, bx - 0.42, by + 0.42, bx, by, color=MUTED, width=1.5)
    text(s, bx - 1.62, by + 0.2, 1.12, 0.3, "better", size=SIZE_SMALL, color=MUTED, align="r")

    cx = CH_X + CH_W + 0.30
    cw = MARGIN_X + CONTENT_W - cx
    gap = 0.14
    ch = (CH_H - 2 * gap) / 3
    for i, ((fill, border, ink), label, head, body) in enumerate(CARDS):
        y = CH_Y + i * (ch + gap)
        box(s, cx, y, cw, ch, fill=fill, line=border, line_w=1.0, radius=0.06)
        text(s, cx + 0.2, y + 0.14, cw - 0.4, 0.24, label, size=SIZE_LABEL, color=ink, bold=True)
        text(s, cx + 0.2, y + 0.40, cw - 0.4, 0.34, head, size=SIZE_BODY, color=TEXT, bold=True)
        text(s, cx + 0.2, y + 0.82, cw - 0.4, ch - 0.9, body, size=SIZE_SMALL, color=MUTED)

    source_line(s, "PLACEHOLDER DATA: replace with measured points · Chart: <benchmark, model, date> · Recipe: <name>")
    notes(s, (
        "这一页报结果。先读坐标轴：横轴是每个用户看到的速度，纵轴是每张卡的吞吐，越往右上越好；"
        "红色是我们的曲线，灰色是对照，每个点旁边标了并发档位。然后按右边三张卡分三段讲：低并发看单步延迟，"
        "中并发看突发负载下的尾延迟，高并发看内存能放下多少会话，每段点名起作用的优化。"
        "最后说清楚数据来自哪个公开基准、哪次运行、哪一天，以及哪些优化不在这次运行里。\n\n"
        "Sources:\n"
        "<benchmark page URL>\n"
        "<public run URL>"
    ))
    return s


if __name__ == "__main__":
    prs = new_deck()
    build(prs)
    out = os.path.join(HERE, ID + ".pptx")
    prs.save(out)
    dpi = sys.argv[1] if len(sys.argv) > 1 else "110"
    subprocess.run(["bash", os.path.join(ROOT, "kit", "render.sh"), out, dpi], check=True)
