"""Capture a public web page for p04_screenshot: full-page PNG + CSS boxes of the parts you want to crop or point at.

    LD_LIBRARY_PATH=<chrome libs> FONTCONFIG_FILE=<fonts.conf> python3 capture.py [URL]
      -> assets/shot_full.png + assets/boxes.json  {"dsf", "url", "boxes": {name: [x, y, w, h] in CSS px}}

Steps, in the order that matters on a live dashboard:
  1. wait for the page to settle, close the first-visit popup (CLOSE finds the popup by a text inside it and clicks
     its icon-only close button);
  2. hide decorations that must not reach a slide (animated canvases, falling leaves, cookie bars) with CSS;
  3. click the series / tabs the slide needs (TICK), closing any popup each click opens;
  4. optional: add an annotation *in the site's own style* by cloning one of its SVG annotation groups, markers
     and leaders and changing only the text and the target (see the ANNOTATE note below);
  5. record the CSS boxes of the labels you crop by or point at, then take the screenshot at device scale DSF.
build.py crops by CSS box × DSF, so a re-capture after the site moves things keeps the same framing.
"""
import asyncio
import glob
import json
import os
import sys

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
URL = sys.argv[1] if len(sys.argv) > 1 else "https://inferencex.semianalysis.com/inference/kimi-k3"
EXE = (glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
       or [None])[0]
DSF = 2
VIEWPORT = {"width": 1600, "height": 1100}
POPUPS = ["Every result is reproducible", "Too much on the chart?"]   # a text inside each popup to close
TICK = ()                                                             # e.g. ("MI355X (ATOM", "MI355X (vLLM)")
HIDE = "canvas.pointer-events-none, [class*=leaf], [class*=Leaf], [class*=cookie] {display:none !important}"
LABELS = {"chart_title": "Total Tokens per", "xlabel": "Interactivity (tok/s/user)"}   # name -> visible text

# CSS box of the last element whose own text contains each label, plus the largest <svg> as "plot"
BOXES = """(labels) => { const out = {};
  for (const [k, t] of Object.entries(labels)) {
    const it = document.evaluate(`//*[contains(normalize-space(text()), "${t}")]`, document, null,
                                 XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    const el = it.snapshotLength ? it.snapshotItem(it.snapshotLength - 1) : null;
    if (el) { const r = el.getBoundingClientRect(); out[k] = [r.x, r.y + scrollY, r.width, r.height]; } }
  const svgs = [...document.querySelectorAll('svg')].map(s => s.getBoundingClientRect())
               .filter(r => r.width > 500 && r.height > 300).sort((a, b) => b.width * b.height - a.width * a.height);
  if (svgs.length) { const r = svgs[0]; out.plot = [r.x, r.y + scrollY, r.width, r.height]; }
  return out; }"""

# close a popup: find a leaf element with the given text, walk up to the first ancestor holding an icon-only button
CLOSE = """(t) => { const el = [...document.querySelectorAll('*')].find(e => e.childElementCount === 0 && e.textContent.trim() === t
                                                         || e.childElementCount === 0 && e.textContent.includes(t));
  if (!el) return false; let c = el;
  for (let i = 0; i < 6 && c.parentElement; i++) { c = c.parentElement;
    const b = [...c.querySelectorAll('button')].find(b => b.innerText.trim() === '');
    if (b) { b.click(); return true; } }
  return false; }"""

# ANNOTATE (optional, per site): clone the site's own annotation so font, stroke and box size match, e.g.
#   const g = document.querySelector('g.<annotation-class>'); const c = g.cloneNode(true);
#   c.querySelector('text').textContent = 'Your label'; g.parentNode.appendChild(c);
# and clone its <marker> / leader <path> for an arrow to your point (getPointAtLength + getScreenCTM to map the
# series point into the annotation layer). Keep the added text free of the site's brand wording.


async def close_popups(pg):
    for t in POPUPS:
        if await pg.evaluate(CLOSE, t):
            print("closed popup:", t)
            await pg.wait_for_timeout(800)


async def main():
    os.makedirs(os.path.join(HERE, "assets"), exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport=VIEWPORT, device_scale_factor=DSF)
        await pg.goto(URL, wait_until="networkidle", timeout=90000)
        await pg.wait_for_timeout(5000)
        await close_popups(pg)
        await pg.add_style_tag(content=HIDE)
        for name in TICK:
            await pg.locator(f"xpath=//*[starts-with(normalize-space(text()), '{name}')]").last.click()
            await pg.wait_for_timeout(2500)
            await close_popups(pg)
        await pg.mouse.move(5, 5)               # no hover tooltip in the shot
        await pg.wait_for_timeout(800)
        boxes = await pg.evaluate(BOXES, LABELS)
        await pg.screenshot(path=os.path.join(HERE, "assets", "shot_full.png"), full_page=True)
        json.dump({"dsf": DSF, "url": URL, "ticked": TICK, "boxes": boxes},
                  open(os.path.join(HERE, "assets", "boxes.json"), "w"), indent=1)
        print(json.dumps(boxes))
        await b.close()


asyncio.run(main())
