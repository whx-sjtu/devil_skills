"""Shared style kit for a forum talk deck (black AAI-day palette, 13.333 x 7.5 in).

Every slide builder imports this module so the slides look like one deck. Taken from the ROCm Forum
"Keep the Agent Warm" deck (V19, 2026-10); see ../../SKILL.md.

Usage (from slides/<id>/build.py):
    HERE = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(HERE, "..", "..", "kit"))
    from style import *
    prs = new_deck()
    s = add_slide(prs, eyebrow="1 · BACKGROUND / EXAMPLE", title="...", subtitle="...", page="04")
    text(s, MARGIN_X, CONTENT_TOP, 6, 0.5, "Hello", size=SIZE_BODY, color=TEXT)
    prs.save("out.pptx")
"""
import os
import re
import urllib.request

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt
from lxml import etree

KIT_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_CACHE = os.path.join(KIT_DIR, "icons")

# ---------------------------------------------------------------- deck settings (edit per talk)
FOOTER_TEXT = "ROCm Forum  |  Your talk title"   # bottom-left on every content page

# ---------------------------------------------------------------- palette
# Semantics (use consistently across slides):
#   CYAN   = model compute / GPU work / eyebrow accent
#   AMBER  = waiting, cost, NEW tokens that must be prefilled
#   GREEN  = reuse / cache hit / saved work
#   RED    = AMD / MI355X highlight (use sparingly: one hero element per slide)
#   VIOLET = host memory / CPU tier (secondary data series only)
# Recoloured after the ATOM AAI-day deck: near-black navy, white text, saturated green / amber / cyan
# outlines instead of grey "soft" tints (those read as hazy on a projector).
BG = "05070D"
PANEL = "0A1220"      # card fill
PANEL_2 = "111C2E"    # raised card / table header
LINE = "2A3B52"       # hairlines, gridlines, card borders
TEXT = "FFFFFF"       # primary text
MUTED = "C3CDD8"      # secondary text
DIM = "8796A8"        # tertiary text, de-emphasised series
CYAN = "00C8FF"
AMBER = "FFB020"
GREEN = "00E676"
RED = "ED1C24"
RED_SOFT = "FF5A5F"   # red for text on black (better contrast than ED1C24)
VIOLET = "D070D0"
GRAY_BAR = "9AA8B8"   # neutral data bar

# Family tones: dark tinted fill + saturated border + saturated text (the AAI-day deck's box style).
# Each tone is (fill, border, text).
SOFT_BLUE = ("06202E", "00C8FF", "00C8FF")
SOFT_GREEN = ("05241A", "00E676", "00E676")
SOFT_AMBER = ("2A1D05", "FFB020", "FFB020")
SOFT_VIOLET = ("24112A", "D070D0", "E8A0E8")
SOFT_SLATE = ("0F1828", "5B6E86", "E2E8F0")
ARROW = "8FA1B6"        # connectors / brackets
HIST_BAR = "5C7088"     # re-sent history in context bars
NEW_BAR = "FFB020"      # new tokens in context bars

FONT = "Arial"

# Type scale (pt). Rule: nothing on a slide below SIZE_FOOT.
SIZE_EYEBROW = 11.5
SIZE_TITLE = 28
SIZE_SUB = 16
SIZE_H2 = 20
SIZE_BODY = 18
SIZE_SMALL = 14
SIZE_LABEL = 12
SIZE_FOOT = 11
SIZE_HERO = 54        # big hero numbers

# Layout grid (inches)
SLIDE_W, SLIDE_H = 13.333, 7.5
MARGIN_X = 0.62
CONTENT_W = 12.03
CONTENT_TOP = 2.05    # first y below the subtitle
CONTENT_BOTTOM = 6.90 # keep the source line + footer free
SOURCE_Y = 6.96
FOOTER_Y = 7.20


def rgb(hex_):
    return RGBColor.from_string(hex_)


# ---------------------------------------------------------------- deck / slide
def new_deck():
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    return prs


def add_slide(prs, eyebrow, title, subtitle=None, page="", footer=True):
    """Blank black slide with the deck's eyebrow / title / subtitle / footer."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(BG)
    text(s, MARGIN_X, 0.29, CONTENT_W, 0.28, eyebrow.upper(), size=SIZE_EYEBROW, color=CYAN, bold=True).name = "eyebrow"
    text(s, MARGIN_X, 0.66, CONTENT_W, 0.6, title, size=SIZE_TITLE, color=TEXT, bold=True).name = "title"
    if subtitle:
        text(s, MARGIN_X, 1.31, CONTENT_W, 0.5, subtitle, size=SIZE_SUB, color=MUTED).name = "subtitle"
    if footer:
        text(s, MARGIN_X, FOOTER_Y, 10.56, 0.24, FOOTER_TEXT, size=10, color=DIM).name = "footer"
        pg = text(s, 12.04, FOOTER_Y, 0.61, 0.24, str(page), size=10, color=DIM, align="r")
        pg.name = "page_no"  # merge.py renumbers slides through this name
    return s


# Families: the talk's groups of techniques, one colour each, the same on the roadmap, the tracker and the
# summary. Rename them per talk; keep at most three or four.
SECTIONS = [("Memory", GREEN), ("Scheduling", AMBER), ("Compute", CYAN)]
SECTION_TONE = {"memory": SOFT_GREEN, "scheduling": SOFT_AMBER, "compute": SOFT_BLUE}


def tracker(slide, active):
    """Small pills top right, one per family; the active one is drawn in its tone. Call right after add_slide."""
    w, gap, h, y = 1.12, 0.08, 0.27, 0.26
    x = MARGIN_X + CONTENT_W - len(SECTIONS) * w - (len(SECTIONS) - 1) * gap
    for name, _ in SECTIONS:
        on = name.lower() == active.lower()
        fill, border, ink = SECTION_TONE[name.lower()]
        pill(slide, x, y, w, h, name, fill=fill if on else PANEL, color=ink if on else DIM, size=SIZE_FOOT,
             bold=on, line=border if on else None)
        x += w + gap


# "Principle" layout (one optimization per slide): schematic panel on the left, three numbered points right.
DIAG_X, DIAG_Y, DIAG_W, DIAG_H = MARGIN_X, 2.02, 6.55, 4.62
PTS_X = DIAG_X + DIAG_W + 0.55
PTS_W = MARGIN_X + CONTENT_W - PTS_X


def diagram_panel(slide, label=None):
    """Quiet card for the left-hand schematic; returns its (x, y, w, h). Optional small caps label inside."""
    box(slide, DIAG_X, DIAG_Y, DIAG_W, DIAG_H, fill=PANEL, line=LINE, line_w=0.75, radius=0.06)
    if label:
        text(slide, DIAG_X + 0.3, DIAG_Y + 0.2, DIAG_W - 0.6, 0.28, label.upper(), size=SIZE_LABEL, color=DIM,
             bold=True)
    return DIAG_X, DIAG_Y, DIAG_W, DIAG_H


def points(slide, items, tone=SOFT_SLATE, stat=None, y0=None, step=None):
    """Right column: up to three (head, line) points numbered 01/02/03, plus an optional key number.

    stat = (value, caption) is drawn under the points in the slide's tone; keep it to one per slide.
    Heads must fit one line (~34 chars); subs at most two lines; caption one line (~50 chars).
    step: point spacing; pass 1.02 when the slide draws its own key-number block instead of `stat`.
    """
    ink = tone[2]
    y = DIAG_Y + 0.12 if y0 is None else y0
    step = step or (1.02 if stat else 1.34)
    for i, (head, sub) in enumerate(items, 1):
        text(slide, PTS_X, y, 0.62, 0.5, "%02d" % i, size=24, color=ink, bold=True)
        text(slide, PTS_X + 0.68, y + 0.02, PTS_W - 0.68, 0.36, head, size=SIZE_BODY, color=TEXT, bold=True)
        if sub:
            text(slide, PTS_X + 0.68, y + 0.38, PTS_W - 0.68, 0.56, [hi(sub, ink)], size=SIZE_SMALL, color=MUTED,
                 line_spacing=1.05)
        y += step
    if stat:
        value, caption = stat
        y = DIAG_Y + DIAG_H - 1.22
        line(slide, PTS_X, y, PTS_X + PTS_W, y, color=LINE, width=0.75)
        text(slide, PTS_X, y + 0.14, PTS_W, 0.62, value, size=36, color=ink, bold=True)
        text(slide, PTS_X, y + 0.80, PTS_W, 0.34, caption, size=SIZE_SMALL, color=MUTED)


_NUM = r"[−+-]?\d[\d,]*(?:\.\d+)?"
_UNIT = r"(?:\s?(?:%|ms|s|GB|GiB|MiB|KiB|×|[Kk]?\s?tok/s(?:/\w+)?|K|k))"
_HI = re.compile(r"(?<![\w#.:/-])(?:%s%s?\s?→\s?%s%s?|%s%s|\d+\.\d+)(?![\w.])"
                 % (_NUM, _UNIT, _NUM, _UNIT, _NUM, _UNIT))


def hi(txt, ink, color=MUTED):
    """Runs for `txt` with measured numbers (ranges with →, values with a unit, decimals) in `ink`."""
    runs, i = [], 0
    for m in _HI.finditer(txt):
        if m.start() > i:
            runs.append({"t": txt[i:m.start()], "color": color})
        runs.append({"t": m.group(0), "color": ink, "bold": True})
        i = m.end()
    if i < len(txt):
        runs.append({"t": txt[i:], "color": color})
    return runs or [{"t": txt, "color": color}]


def backdrop(slide, img=os.path.join(KIT_DIR, "bg", "swirl_subtle.jpg")):
    """Full-slide swirl image behind everything (cover / summary / appendix only; content pages stay plain BG)."""
    pic = slide.shapes.add_picture(img, 0, 0, Inches(SLIDE_W), Inches(SLIDE_H))
    pic.name = "backdrop"
    tree = slide.shapes._spTree
    tree.remove(pic._element)
    tree.insert(2, pic._element)
    return pic


def source_line(slide, txt, y=SOURCE_Y):
    return text(slide, MARGIN_X, y, CONTENT_W, 0.24, txt, size=SIZE_FOOT, color=DIM)


def notes(slide, txt):
    slide.notes_slide.notes_text_frame.text = txt


def click_fade(slide, shapes, ms=300):
    """One click per shape, in order: it fades in over ms in Slide Show (the speaker sets the pace).
    PDF / thumbnails draw every shape, so the last one on top is what they show."""
    P = "http://schemas.openxmlformats.org/presentationml/2006/main"
    ids = iter(range(3, 100000))
    clicks = []
    for sh in shapes:
        a, b, c, d, e = (next(ids) for _ in range(5))
        tgt = '<p:tgtEl><p:spTgt spid="%d"/></p:tgtEl>' % sh.shape_id
        clicks.append(
            f'<p:par><p:cTn id="{a}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{b}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{c}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" '
            f'nodeType="clickEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:set><p:cBhvr><p:cTn id="{d}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst>'
            f'</p:cTn>{tgt}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:to><p:strVal val="visible"/></p:to></p:set>'
            f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{e}" dur="{ms}"/>{tgt}</p:cBhvr>'
            f'</p:animEffect></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    timing = etree.fromstring(
        f'<p:timing xmlns:p="{P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
        '<p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq">'
        '<p:childTnLst>' + "".join(clicks) + '</p:childTnLst></p:cTn>'
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
        '</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
    sld = slide._element
    for old in sld.findall(qn("p:timing")):
        sld.remove(old)
    ext = sld.find(qn("p:extLst"))          # schema order: cSld, clrMapOvr, transition, timing, extLst
    if ext is not None:
        ext.addprevious(timing)
    else:
        sld.append(timing)


# ---------------------------------------------------------------- text
_ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
_ANCHOR = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}


def _style_run(run, size, color, bold=False, italic=False, font=FONT):
    f = run.font
    f.name = font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = rgb(color)


def text(slide, x, y, w, h, content, size=SIZE_BODY, color=TEXT, bold=False, italic=False,
         align="l", anchor="t", line_spacing=None, wrap=True):
    """Add a text box.

    `content` may be:
      - a str (newlines become paragraphs), or
      - a list of paragraphs, each a str or a list of runs; a run is a str or a dict
        {"t": str, "size":, "color":, "bold":, "italic":}.
    """
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = wrap
    tf.margin_left = tf.margin_right = Inches(0)
    tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = _ANCHOR[anchor]
    paras = content.split("\n") if isinstance(content, str) else content
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = _ALIGN[align]
        if line_spacing:
            p.line_spacing = line_spacing
        runs = [para] if isinstance(para, (str, dict)) else para
        for r in runs:
            if isinstance(r, str):
                r = {"t": r}
            run = p.add_run()
            run.text = r["t"]
            _style_run(run, r.get("size", size), r.get("color", color), r.get("bold", bold), r.get("italic", italic))
    return tb


# ---------------------------------------------------------------- shapes
def box(slide, x, y, w, h, fill=PANEL, line=None, line_w=1.0, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
        txt=None, size=SIZE_BODY, color=TEXT, bold=False, align="c", anchor="m", pad=0.1):
    """Filled (rounded) rectangle, optionally with centred text. radius is in inches."""
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(line_w)
    shp.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE and min(w, h) > 0:
        shp.adjustments[0] = max(0.0, min(0.5, radius / min(w, h)))
    tf = shp.text_frame
    tf.margin_left = tf.margin_right = Inches(pad)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.word_wrap = True
    tf.vertical_anchor = _ANCHOR[anchor]
    if txt is not None:
        paras = txt.split("\n") if isinstance(txt, str) else txt
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = _ALIGN[align]
            runs = [para] if isinstance(para, (str, dict)) else para
            for r in runs:
                if isinstance(r, str):
                    r = {"t": r}
                run = p.add_run()
                run.text = r["t"]
                _style_run(run, r.get("size", size), r.get("color", color), r.get("bold", bold), r.get("italic", False))
    return shp


def pill(slide, x, y, w, h, txt, fill=PANEL_2, color=TEXT, size=SIZE_LABEL, bold=True, line=None):
    return box(slide, x, y, w, h, fill=fill, line=line, radius=h / 2, txt=txt, size=size, color=color, bold=bold, pad=0.06)


def line(slide, x1, y1, x2, y2, color=LINE, width=1.5, dash=False, arrow_end=False, arrow_start=False):
    """Straight connector; optional arrowheads and dash."""
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    if dash:
        d = etree.SubElement(ln, qn("a:prstDash"))
        d.set("val", "dash")
    if arrow_start:
        e = etree.SubElement(ln, qn("a:headEnd"))
        e.set("type", "triangle"); e.set("w", "med"); e.set("len", "med")
    if arrow_end:
        e = etree.SubElement(ln, qn("a:tailEnd"))
        e.set("type", "triangle"); e.set("w", "med"); e.set("len", "med")
    return c


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.75, dash=False):
    return line(slide, x1, y1, x2, y2, color=color, width=width, dash=dash, arrow_end=True)


def elbow(slide, pts, color=MUTED, width=1.75, dash=False, arrow_end=True):
    """Poly-line through [(x,y), ...] built from straight connectors; arrowhead on the last segment."""
    for i in range(len(pts) - 1):
        (a, b), (c, d) = pts[i], pts[i + 1]
        line(slide, a, b, c, d, color=color, width=width, dash=dash,
             arrow_end=arrow_end and i == len(pts) - 2)


# ---------------------------------------------------------------- emphasis (lit / dim, never a solid red fill)
def lit_box(slide, x, y, w, h, radius=0.07):
    """A box the page is about: raised fill, brighter border, white text on it."""
    return box(slide, x, y, w, h, fill=PANEL_2, line=HIST_BAR, line_w=1.25, radius=radius)


def dim_box(slide, x, y, w, h, radius=0.07):
    """Context the page does not cover: dark fill, thin border; write the name only, in DIM."""
    return box(slide, x, y, w, h, fill=PANEL, line=LINE, line_w=0.75, radius=radius)


def accent_stripe(slide, x, y, h, color=RED, inset=0.12):
    """Thin stripe inside the left edge of the box at (x, y, h): the AMD hero mark instead of a red fill."""
    return box(slide, x + 0.06, y + inset, 0.06, h - 2 * inset, fill=color, radius=0.0, shape=MSO_SHAPE.RECTANGLE)


def family_chips(slide, cx, y, families, w=1.04, gap=0.08, h=0.24):
    """Family pills centred on cx and on y; pass a box's top edge as y and they sit on it like badges."""
    x = cx - (len(families) * w + (len(families) - 1) * gap) / 2
    for name in families:
        fill, border, ink = SECTION_TONE[name.lower()]
        pill(slide, x, y - h / 2, w, h, name, fill=fill, color=ink, size=SIZE_FOOT, line=border)
        x += w + gap


def mix(fg, bg=BG, a=0.16):
    """Hex colour fg blended over bg with alpha a: tinted fills on black (icon tiles, tinted cards)."""
    f = [int(fg[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(bg[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(b[i] + (f[i] - b[i]) * a):02X}" for i in range(3))


def group(slide, shapes, name=None):
    """Move already-drawn shapes into one group, e.g. one click_fade step made of a box, a label and an arrow."""
    g = slide.shapes.add_group_shape()
    for sh in shapes:
        g._element.append(sh._element)      # lxml moves the element out of the slide tree
    g.shapes._recalculate_extents()
    if name:
        g.name = name
    return g


# ---------------------------------------------------------------- icons (Lucide, ISC license)
def icon(slide, name, x, y, size=0.4, color=CYAN, stroke=2.0):
    """Place a Lucide icon (https://lucide.dev/icons) as a PNG. `name` e.g. 'wrench', 'cpu', 'database'."""
    os.makedirs(ICON_CACHE, exist_ok=True)
    svg_path = os.path.join(ICON_CACHE, f"{name}.svg")
    if not os.path.exists(svg_path):
        url = f"https://cdn.jsdelivr.net/npm/lucide-static@latest/icons/{name}.svg"
        urllib.request.urlretrieve(url, svg_path)
    png_path = os.path.join(ICON_CACHE, f"{name}_{color}_{stroke}.png")
    if not os.path.exists(png_path):
        import cairosvg
        svg = open(svg_path).read().replace("currentColor", "#" + color)
        svg = svg.replace('stroke-width="2"', f'stroke-width="{stroke}"')
        cairosvg.svg2png(bytestring=svg.encode(), write_to=png_path, output_width=256, output_height=256)
    return slide.shapes.add_picture(png_path, Inches(x), Inches(y), Inches(size), Inches(size))


# ---------------------------------------------------------------- charts
def style_chart_text(chart, size=SIZE_LABEL, color=MUTED):
    """Dark-theme a native chart: Arial, muted labels, no chart background."""
    chart.font.name = FONT
    chart.font.size = Pt(size)
    chart.font.color.rgb = rgb(color)
    # transparent chart + plot area
    cs = chart._chartSpace
    for tag in ("c:spPr",):
        for el in cs.findall(qn(tag)):
            cs.remove(el)
    sppr = etree.SubElement(cs, qn("c:spPr"))
    etree.SubElement(sppr, qn("a:noFill"))
    ln = etree.SubElement(sppr, qn("a:ln"))
    etree.SubElement(ln, qn("a:noFill"))


def style_axis(axis, color=MUTED, size=SIZE_LABEL, grid=False, grid_color=LINE, line_color=LINE, visible=True):
    axis.visible = visible
    axis.tick_labels.font.name = FONT
    axis.tick_labels.font.size = Pt(size)
    axis.tick_labels.font.color.rgb = rgb(color)
    axis.has_major_gridlines = grid
    if grid:
        gl = axis.major_gridlines.format.line
        gl.color.rgb = rgb(grid_color)
        gl.width = Pt(0.75)
    axis.format.line.color.rgb = rgb(line_color)


__all__ = [n for n in dir() if not n.startswith("_")] + ["_style_run"]
