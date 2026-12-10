"""Merge the deck: per-slide builders in deck order -> one pptx, renumber, lint, render, contact sheet.

    python3 merge.py               # build + render -> <DECK>.pptx / .pdf / _pN.png + contact_sheet.png
    python3 merge.py --no-render
    python3 merge.py --wip         # only slides whose agent already rendered them once -> <DECK>-wip.pptx

Run with a python that has python-pptx, pymupdf and Pillow (e.g. `export PATH=/usr/bin:$PATH`).
"""
import glob
import importlib.util
import os
import re
import subprocess
import sys

R = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(R, "kit"))
from style import SLIDE_H, SLIDE_W, new_deck  # noqa: E402
from pptx.util import Inches  # noqa: E402

DECK = "My-Talk"

# (directory, builder file) in deck order; see PLAN.md. Comment a page out instead of deleting it, with the
# date and the reason, so the history of the owner's rulings stays readable.
ORDER = [
    ("slides/p01_cover", "build.py"),
    ("slides/p02_agenda", "build.py"),
    ("slides/p03_steps", "build.py"),
    ("slides/p04_screenshot", "build.py"),
    ("slides/p05_arch", "build.py"),
    ("slides/p06_principle", "build.py"),
    ("slides/p07_chart", "build.py"),
    ("slides/p08_summary", "build.py"),
    ("slides/a00_appendix", "build.py"),
    # detailed pages kept for Q&A: the eyebrow is relabelled "BACKUP Bn · <topic>"
    ("slides/b01_detail", "build.py"),
]
BACKUP = {d: "B%d" % i for i, d in enumerate([
    "slides/b01_detail"], 1)}

WIP = "--wip" in sys.argv
OUT = os.path.join(R, DECK + ("-wip" if WIP else "") + ".pptx")
# strings that must never reach a public deck (slide text or notes): private repos, chat / drive links, home
# paths, internal hostnames, unreleased commit ids. Extend per talk.
PRIVATE = re.compile(r"LLM-Booster|wuhuikx|teams\.microsoft|sharepoint|amdcloud|/home/|/shared/|"
                     r"github\.com/AMD-ROCm-Internal", re.I)
TITLE_MAX = 60     # characters on one 28 pt line
FONT_MIN = 11      # pt; footer and page number are exempt


def load(d, f, prs):
    d = os.path.join(R, d)
    name = "b_" + os.path.basename(d)
    spec = importlib.util.spec_from_file_location(name, os.path.join(d, f))
    mod = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    os.chdir(d)
    sys.path.insert(0, d)
    try:
        spec.loader.exec_module(mod)
        mod.build(prs)
    finally:
        sys.path.remove(d)
        os.chdir(cwd)


def relabel_backup(slide, tag):
    """'3 · OPTIMIZATIONS / MEMORY: DCP' -> 'BACKUP B8 · MEMORY: DCP' on the eyebrow."""
    for sh in slide.shapes:
        if sh.name == "eyebrow" and sh.has_text_frame:
            r = sh.text_frame.paragraphs[0].runs[0]
            r.text = "BACKUP %s · %s" % (tag, re.sub(r"^[^/]*/\s*", "", r.text))
            return


def lint(prs):
    issues = []
    W, H = Inches(SLIDE_W), Inches(SLIDE_H)
    for i, s in enumerate(prs.slides, 1):
        texts = []
        for sh in s.shapes:
            if sh.name != "backdrop" and None not in (sh.left, sh.width) and \
                    (sh.left < 0 or sh.top < 0 or sh.left + sh.width > W + 9525 or sh.top + sh.height > H + 9525):
                issues.append(f"slide {i}: '{sh.name}' runs off the slide")
            if not sh.has_text_frame:
                continue
            texts.append(sh.text_frame.text)
            if sh.name == "title" and len(sh.text_frame.text) > TITLE_MAX:
                issues.append(f"slide {i}: title {len(sh.text_frame.text)} chars > {TITLE_MAX}")
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.size is not None and r.font.size.pt < FONT_MIN and sh.name not in ("page_no", "footer") \
                            and r.text.strip():
                        issues.append(f"slide {i}: {r.font.size.pt}pt '{r.text[:40]}'")
        if s.has_notes_slide:
            nt = s.notes_slide.notes_text_frame.text
            texts.append(nt)
            if "Sources:" not in nt and i > 1:
                issues.append(f"slide {i}: notes have no 'Sources:' block")
        for m in PRIVATE.finditer("\n".join(texts)):
            issues.append(f"slide {i}: PRIVATE string '{m.group(0)}'")
    return issues


def contact_sheet(pngs, out, cols=4, gap=10):
    from PIL import Image, ImageDraw
    ims = [Image.open(p) for p in pngs]
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * gap, rows * (h + 22) + (rows + 1) * gap), (40, 40, 40))
    dr = ImageDraw.Draw(sheet)
    for i, im in enumerate(ims):
        x, y = gap + (i % cols) * (w + gap), gap + (i // cols) * (h + 22 + gap)
        dr.text((x, y), f"{i + 1}", fill=(230, 230, 230))
        sheet.paste(im, (x, y + 18))
    sheet.save(out)


def main():
    prs = new_deck()
    missing = []
    for d, f in ORDER:
        if not os.path.exists(os.path.join(R, d, f)) or (WIP and not glob.glob(os.path.join(R, d, "*_p1.png"))):
            missing.append(d)
            continue
        n0 = len(prs.slides)
        try:
            load(d, f, prs)
            if d in BACKUP:
                relabel_backup(prs.slides[n0], BACKUP[d])
            print("built", d)
        except Exception as e:  # a builder still being edited: drop whatever it half-added
            print("FAILED", d, repr(e)[:200])
            missing.append(d)
            ids = prs.slides._sldIdLst
            for sid in list(ids)[n0:]:
                prs.part.drop_rel(sid.rId)
                ids.remove(sid)
    for i, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            if sh.name == "page_no" and sh.has_text_frame:
                r = sh.text_frame.paragraphs[0].runs
                if r:
                    r[0].text = f"{i:02d}"
    prs.save(OUT)
    print("saved", OUT, "slides:", len(prs.slides), "missing:", missing)
    for x in lint(prs):
        print("LINT", x)
    if "--no-render" in sys.argv:
        return
    pngs = subprocess.run(["bash", os.path.join(R, "kit", "render.sh"), OUT, "60"], capture_output=True, text=True,
                          check=True).stdout.split()
    pngs = sorted([p for p in pngs if p.endswith(".png")], key=lambda p: int(p.rsplit("_p", 1)[1][:-4]))
    contact_sheet(pngs, os.path.join(R, "contact_sheet" + ("_wip" if WIP else "") + ".png"))
    print("pages", len(pngs))


if __name__ == "__main__":
    main()
