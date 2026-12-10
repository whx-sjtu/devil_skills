"""ATOMCompass deck style for python-pptx.

Tokens and geometry are measured from Jiong Gong's "ATOMCompass_exec - 20261013.pptx"
(see SOURCE.md). Units are inches on a 13.333 x 7.5 slide.

    python3 compass_style.py demo.pptx   # builds the layout demo
"""

import sys

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

# Palette. TEAL = ours / good / done. RED = the one number or date to look at,
# kicker on light pages, "today". AMBER = caution (known gap, risk, projection).
INK, BODY, MUTED, SUBTLE = "2B2F36", "4A505B", "6B7280", "5A616E"
FAINT, ARROW, GRID, RULE = "8B93A1", "A0A7B2", "E2E5EA", "E1E4E8"
TEAL, RED, AMBER, WHITE = "0E7C7B", "C8102E", "B26B00", "FFFFFF"
LIGHT_TONES = {  # fill, border
    "neutral": ("F4F5F7", "F4F5F7"),
    "teal": ("F0F7F6", "F0F7F6"),
    "red": ("FDF3F4", "FDF3F4"),
    "amber": ("FBF4EA", AMBER),
    "teal_edge": ("F0F7F6", TEAL),
    "night": ("1E2A2A", TEAL),  # dark callout on a light page
}
DARK_BG, DARK_CARD, DARK_EDGE, DARK_TEXT, DARK_LABEL = "16181D", "22252C", "2E323B", "C7CCD6", "8B93A1"
DARK_TONES = {"neutral": (DARK_CARD, DARK_EDGE), "teal": ("1E2A2A", TEAL)}

HEAD, TEXT, EA = "Arial", "Calibri", "Microsoft YaHei"
X0, CW = 0.60, 12.10  # left margin, content width
RADIUS = 0.06  # corner radius, constant in inches


def _rgb(h):
    return RGBColor.from_string(h)


class Deck:
    def __init__(self, footer):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(13.333), Inches(7.5)
        self.footer = footer
        self.n = 0

    # ---------- primitives ----------

    def text(self, s, x, y, w, h, paras, size=11, color=BODY, bold=False, italic=False,
             font=TEXT, align="l", anchor="ctr", spc=None, bullet=False, after=0):
        """paras: str ('\\n' splits paragraphs) or list of paragraphs; a paragraph is a
        str or a list of (text, {size,color,bold,italic,font}) runs."""
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "ctr": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        if isinstance(paras, str):
            paras = paras.split("\n")
        base = dict(size=size, color=color, bold=bold, italic=italic, font=font)
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            p.space_after = Pt(after)
            if bullet:
                pPr = p._p.get_or_add_pPr()
                pPr.set("marL", "228600")
                pPr.set("indent", "-228600")
                etree.SubElement(pPr, qn("a:buChar")).set("char", "•")
            for txt, over in ([(para, {})] if isinstance(para, str) else para):
                st = {**base, **over}
                r = p.add_run()
                r.text = txt
                f = r.font
                f.size, f.bold, f.italic, f.name = Pt(st["size"]), st["bold"], st["italic"], st["font"]
                f.color.rgb = _rgb(st["color"])
                rPr = r._r.get_or_add_rPr()
                etree.SubElement(rPr, qn("a:ea")).set("typeface", EA)
                if spc:
                    rPr.set("spc", str(spc))
        return tb

    def box(self, s, x, y, w, h, fill=None, line=None, lw=1.0, round=True, shadow=False,
            dash=None, shape=None):
        shp = s.shapes.add_shape(shape or (MSO_SHAPE.ROUNDED_RECTANGLE if round else MSO_SHAPE.RECTANGLE),
                                 Inches(x), Inches(y), Inches(w), Inches(h))
        if shape is None and round:
            shp.adjustments[0] = min(0.5, RADIUS / min(w, h))
        if fill:
            shp.fill.solid()
            shp.fill.fore_color.rgb = _rgb(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = _rgb(line)
            shp.line.width = Pt(lw)
            if dash:
                shp.line.dash_style = dash
        else:
            shp.line.fill.background()
        if shadow:  # 12pt blur, 2pt down, 10% black
            eff = etree.SubElement(shp._element.spPr, qn("a:effectLst"))
            sh = etree.SubElement(eff, qn("a:outerShdw"), blurRad="152400", dist="25400",
                                  dir="5400000", algn="bl", rotWithShape="0")
            etree.SubElement(etree.SubElement(sh, qn("a:srgbClr"), val="000000"), qn("a:alpha"), val="10000")
        shp.text_frame.text = ""
        return shp

    def line(self, s, x1, y1, x2, y2, color=RULE, lw=1.0, dash=None, arrow=False):
        c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb = _rgb(color)
        c.line.width = Pt(lw)
        if dash:
            c.line.dash_style = dash
        if arrow:
            etree.SubElement(c.line._get_or_add_ln(), qn("a:tailEnd"), type="triangle", w="med", len="med")
        return c

    # ---------- page frame ----------

    def _slide(self, dark):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        if dark:
            s.background.fill.solid()
            s.background.fill.fore_color.rgb = _rgb(DARK_BG)
        self.n += 1
        return s

    def notes(self, s, text):
        s.notes_slide.notes_text_frame.text = text

    def cover(self, title, subtitle, tagline, status, date, notes=None):
        """status: list of short phrases; the first is highlighted in teal."""
        s = self._slide(True)
        self.text(s, X0, 2.05, 7.6, 1.15, title, size=60, bold=True, color=WHITE, font=HEAD)
        self.text(s, X0, 3.22, 7.6, 0.55, subtitle, size=26, bold=True, color=TEAL, font=HEAD)
        self.text(s, X0, 3.85, 7.6, 0.45, tagline, size=18, color=DARK_TEXT)
        self.box(s, X0, 4.62, 6.9, 0.62, DARK_CARD, "343945")
        runs = []
        for i, item in enumerate(status):
            if i:
                runs.append(("   ·   ", {"color": FAINT}))
            runs.append((item, {"color": TEAL, "bold": True} if i == 0 else {"color": DARK_TEXT}))
        self.text(s, X0 + 0.22, 4.62, 6.6, 0.62, [runs], size=13)
        self.text(s, X0, 5.55, CW, 0.30, date, size=12, color=MUTED)
        # dial mark: two rings, four ticks, a red needle through a teal hub
        cx, cy, r = 10.575, 3.325, 2.025
        self.box(s, cx - r, cy - r, 2 * r, 2 * r, DARK_BG, DARK_EDGE, 1.5, shape=MSO_SHAPE.OVAL)
        self.box(s, cx - 1.275, cy - 1.275, 2.55, 2.55, DARK_BG, "262A33", shape=MSO_SHAPE.OVAL)
        for x1, y1, x2, y2 in [(0, -r, 0, -r + .32), (0, r - .32, 0, r), (-r, 0, -r + .32, 0), (r - .32, 0, r, 0)]:
            self.line(s, cx + x1, cy + y1, cx + x2, cy + y2, "3C4250", 1.5)
        self.line(s, cx - 0.95, cy - 0.95, cx + 0.95, cy + 0.95, RED, 2.5)
        self.box(s, cx - 0.135, cy - 0.135, 0.27, 0.27, TEAL, TEAL, shape=MSO_SHAPE.OVAL)
        if notes:
            self.notes(s, notes)
        return s

    def page(self, kicker, title, dark=False, stamp=None, notes=None):
        """Kicker (spaced caps) + claim title + footer. Body goes in y 1.5 .. 6.3."""
        s = self._slide(dark)
        self.text(s, X0, 0.32, CW, 0.26, kicker.upper(), size=12, bold=True, font=HEAD, spc=200,
                  color=TEAL if dark else RED)
        self.text(s, X0, 0.60, CW, 0.72, title, size=28, bold=True, font=HEAD, anchor="t",
                  color=WHITE if dark else INK)
        if stamp:
            self.text(s, 10.5, 0.32, 2.2, 0.26, stamp, size=11, bold=True, color=MUTED, align="r")
        fc = SUBTLE if dark else MUTED
        self.text(s, X0, 6.98, 7.0, 0.28, self.footer, size=9, color=fc)
        self.text(s, 12.10, 6.98, 0.60, 0.28, str(self.n), size=9, color=fc, align="r")
        if notes:
            self.notes(s, notes)
        s._dark = dark
        return s

    def source(self, s, text, y=6.35):
        self.text(s, X0, y, CW, 0.34, text, size=9.5, italic=True, color=MUTED)

    # ---------- components ----------

    def card(self, s, x, y, w, h, tone="neutral"):
        dark = getattr(s, "_dark", False)
        fill, edge = (DARK_TONES if dark else LIGHT_TONES)[tone]
        return self.box(s, x, y, w, h, fill, edge, shadow=not dark and tone in ("neutral", "teal", "red"))

    def section(self, s, x, y, w, label, color=TEAL):
        self.text(s, x, y, w, 0.26, label.upper(), size=11, bold=True, font=HEAD, spc=100, color=color)

    def stat(self, s, x, y, w, value, label, detail=None, color=TEAL, size=24):
        """Big number, bold label under it, optional one-line qualifier."""
        dark = getattr(s, "_dark", False)
        self.text(s, x, y, w, 0.50, value, size=size, bold=True, font=HEAD, color=color)
        self.text(s, x, y + 0.50, w, 0.26, label, size=11, bold=not dark, color=DARK_LABEL if dark else INK)
        if detail:
            self.text(s, x, y + 0.76, w, 0.30, detail, size=9.5, color=DARK_TEXT if dark else SUBTLE)

    def callout(self, s, x, y, w, h, label, body, tone="amber"):
        """Bordered box with a spaced-caps label. tone: amber (gap/risk), teal_edge, night."""
        self.box(s, x, y, w, h, *LIGHT_TONES[tone], lw=1.25)
        self.text(s, x + 0.24, y + 0.12, w - 0.48, 0.26, label.upper(), size=10.5, bold=True,
                  font=HEAD, spc=100, color=AMBER if tone == "amber" else TEAL)
        self.text(s, x + 0.24, y + 0.42, w - 0.48, h - 0.54, body, size=11, anchor="t",
                  color=WHITE if tone == "night" else INK)

    def badge(self, s, x, y, n, color=TEAL, d=0.34):
        self.box(s, x, y, d, d, color, color, shape=MSO_SHAPE.OVAL)
        self.text(s, x, y, d, d, str(n), size=13, bold=True, font=HEAD, color=WHITE, align="c")

    def pill(self, s, x, y, w, label, filled=True, color=TEAL):
        self.box(s, x, y, w, 0.28, color if filled else LIGHT_TONES["teal"][0], color, lw=1.25)
        self.text(s, x, y, w, 0.28, label.upper(), size=9.5, bold=True, font=HEAD, align="c",
                  color=WHITE if filled else color)

    def table(self, s, x, y, w, header, rows, first_w=None, ours=1, tinted=0, row_h=0.41):
        """Comparison table. header[ours] gets the teal head; the first `tinted` rows are
        tinted and bold (the rows only we have). Cells: str, or a list of runs (see yes/no)."""
        n = len(header)
        first_w = first_w or w * 0.34
        gf = s.shapes.add_table(len(rows) + 1, n, Inches(x), Inches(y), Inches(w), Inches(row_h * (len(rows) + 1)))
        t = gf.table
        tblPr = t._tbl.tblPr
        for a in ("firstRow", "bandRow"):
            tblPr.set(a, "0")
        t.columns[0].width = Inches(first_w)
        for j in range(1, n):
            t.columns[j].width = Inches((w - first_w) / (n - 1))
        for i in range(len(rows) + 1):
            t.rows[i].height = Inches(row_h)
            for j in range(n):
                head = i == 0
                fill = (TEAL if j == ours else DARK_BG) if head else ("F0F7F6" if i <= tinted else WHITE)
                val = header[j] if head else rows[i - 1][j]
                c = t.cell(i, j)
                c.fill.solid()
                c.fill.fore_color.rgb = _rgb(fill)
                c.margin_left = c.margin_right = Inches(0.08)
                c.vertical_anchor = MSO_ANCHOR.MIDDLE
                tcPr = c._tc.get_or_add_tcPr()
                for k, side in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):
                    ln = etree.Element(qn(side), w="9525")
                    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr"), val=GRID)
                    tcPr.insert(k, ln)
                tf = c.text_frame
                runs = [(val, {})] if isinstance(val, str) else val
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
                for txt, over in runs:
                    r = p.add_run()
                    r.text = txt
                    f = r.font
                    f.name = HEAD if head else TEXT
                    f.size = Pt(over.get("size", 12 if head else 11))
                    f.bold = over.get("bold", head or (j == 0 and i <= tinted))
                    f.color.rgb = _rgb(over.get("color", WHITE if head else INK))
                    etree.SubElement(r._r.get_or_add_rPr(), qn("a:ea")).set("typeface", EA)
        return gf

    def save(self, path):
        self.prs.save(path)


def yes(note=""):
    return [("Yes", {"color": TEAL, "bold": True})] + ([("  " + note, {"color": BODY})] if note else [])


def no(note=""):
    return [("No", {"color": RED, "bold": True})] + ([("  " + note, {"color": BODY})] if note else [])


def demo(path):
    """One page per layout in SKILL.md. Placeholder text only."""
    d = Deck("Project  ·  status and plan  ·  <Month YYYY>")
    d.cover("Project", "Status and v1 plan", "One line: what it is, for whom, where it lives",
            ["PoC done", "design approved", "v1 by <date>"], "<Month YYYY>",
            notes="N slides: why, what only we do, progress, plan, progress vs plan, risks, the ask.")

    s = d.page("Why", "Claim title: the problem in one sentence", dark=True,
               notes="Source of every number on this page.")
    d.text(s, X0, 1.85, 4.4, 1.25, "N%", size=72, bold=True, font=HEAD, color=RED)
    d.text(s, X0, 3.12, 4.3, 0.80, "what the red number means, today", size=14, color=DARK_TEXT)
    d.text(s, X0, 4.10, 4.4, 1.00, "N%", size=60, bold=True, font=HEAD, color=TEAL)
    d.text(s, X0, 5.10, 4.3, 0.80, "what it becomes with the project", size=14, color=DARK_TEXT)
    for k, (v, lab, why) in enumerate([("<count>", "label", "where the count comes from"),
                                       ("<cost>", "label", "how the cost is computed"),
                                       ("<result>", "label, measured", "the one measured result"),
                                       ("<n × m>", "label", "why the cost repeats")]):
        y = 1.85 + k * 1.10
        d.card(s, 5.35, y, 7.35, 1.00, "teal" if k == 2 else "neutral")
        d.text(s, 5.55, y + 0.08, 1.9, 0.45, v, size=22, bold=True, font=HEAD, color=TEAL)
        d.text(s, 5.55, y + 0.54, 1.9, 0.38, lab, size=10, color=DARK_LABEL)
        d.text(s, 7.60, y + 0.08, 4.95, 0.84, why, size=11, color=DARK_TEXT)
    d.source(s, "Which numbers are estimates and which are measured, and where each comes from.")

    s = d.page("What only we do", "Claim title: what is still ours alone")
    d.table(s, X0, 1.55, CW, ["", "Ours", "Alt A", "Alt B", "Alt C"],
            [["Capability only we have", yes("detail"), no("why not"), no(), no()],
             ["Second differentiator", yes(), no("why not"), no(), no()],
             ["Third differentiator", yes(), no(), no("why not"), no()],
             ["Table stakes", yes(), yes(), yes(), yes("via X")],
             ["Table stakes", yes(), yes(), no(), yes()],
             ["Table stakes", yes(), yes(), yes(), no()],
             ["Table stakes", yes(), no("why not"), yes(), yes()],
             ["Table stakes", yes(), yes(), yes(), yes()]],
            first_w=4.1, tinted=3)
    for k, (h, b) in enumerate([("Alt A · merged <date>", "What it does and what it validates for us."),
                                ("Alt B · merged <date>", "What it does and what it validates for us.")]):
        x = X0 + k * 6.15
        d.card(s, x, 5.78, 5.95, 0.98)
        d.text(s, x + 0.22, 5.86, 5.5, 0.28, h, size=11, bold=True, font=HEAD, color=INK)
        d.text(s, x + 0.22, 6.14, 5.55, 0.56, b, size=10.5, anchor="t")

    s = d.page("Progress", "Claim title: from A, to B, to C")
    for k, (name, when, body) in enumerate([("PoC", "<dates>", "What was shown."), ("Learnings", "<date>", "What it taught."),
                                            ("Design", "approved <date>", "What was decided."),
                                            ("Development", "since <date>", "Where it is now.")]):
        x, now = X0 + k * 3.08, k == 3
        d.card(s, x, 1.50, 2.87, 1.95, "red" if now else "neutral")
        d.badge(s, x + 0.20, 1.64, k + 1, RED if now else TEAL)
        d.text(s, x + 0.64, 1.62, 2.07, 0.38, name, size=14, bold=True, font=HEAD, color=INK)
        d.text(s, x + 0.20, 2.08, 2.47, 0.24, when, size=10, bold=True, color=RED if now else TEAL)
        d.text(s, x + 0.20, 2.36, 2.47, 1.05, body, size=10.5, anchor="t")
        if k < 3:
            d.text(s, x + 2.85, 2.25, 0.25, 0.40, "▸", size=14, color=ARROW, font=HEAD, align="c")
    d.section(s, X0, 3.64, 6.0, "Proven in the PoC")
    for k in range(4):
        x = X0 + k * 3.08
        d.card(s, x, 3.98, 2.87, 1.20, "teal")
        d.stat(s, x + 0.20, 4.04, 2.47, "≤ N%", "metric", "scope of the measurement")
    d.callout(s, X0, 5.40, 5.95, 1.30, "Known gap, cause found", "What is off, by how much, and why.")
    d.callout(s, 6.75, 5.40, 5.95, 1.30, "Critical path: <item>", "Why it gates the plan, and its state.", "teal_edge")

    s = d.page("Risks", "What could move the date, and what we do about it")
    for k in range(6):
        x, y = X0 + (k % 2) * 6.15, 1.55 + (k // 2) * 1.72
        d.card(s, x, y, 5.95, 1.58)
        d.box(s, x + 0.22, y + 0.20, 0.16, 0.16, RED if k < 2 else AMBER, shape=MSO_SHAPE.OVAL)
        d.text(s, x + 0.50, y + 0.12, 5.25, 0.32, "Risk in one line", size=13, bold=True, font=HEAD, color=INK)
        d.text(s, x + 0.50, y + 0.46, 5.25, 0.50, "Why it is a risk, with the fact behind it.", size=10.5, anchor="t")
        d.text(s, x + 0.50, y + 0.98, 5.25, 0.54,
               [[("Mitigation  ", {"bold": True, "color": TEAL}), ("What we do, and when.", {})]], size=10.5, anchor="t")

    s = d.page("The ask", "Claim title: what we need, counted", dark=True)
    for k, (v, c) in enumerate([("+N", TEAL), ("N", TEAL), ("1", RED)]):
        x = X0 + k * 4.13
        d.card(s, x, 1.62, 3.83, 4.0)
        d.text(s, x + 0.28, 1.78, 3.3, 0.70, v, size=40, bold=True, font=HEAD, color=c)
        d.text(s, x + 0.28, 2.50, 3.3, 0.34, "What, until when", size=14, bold=True, font=HEAD, color=WHITE)
        d.text(s, x + 0.28, 2.95, 3.3, 1.75, "item one\nitem two", size=11, color="C0C6D0", anchor="t", bullet=True, after=4)
        d.text(s, x + 0.28, 4.78, 3.3, 0.72, "What happens without it.", size=10, italic=True, color=DARK_LABEL, anchor="t")
    d.box(s, X0, 5.82, CW, 0.92, "1E2A2A", TEAL)
    d.text(s, X0 + 0.3, 5.88, CW - 0.6, 0.80,
           [[("The condition the dates assume.  ", {"bold": True, "color": WHITE}), ("What is not an ask.", {})]],
           size=11.5, color=DARK_TEXT)
    d.save(path)


if __name__ == "__main__":
    demo(sys.argv[1] if len(sys.argv) > 1 else "compass_demo.pptx")
