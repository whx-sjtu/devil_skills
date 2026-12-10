"""Render a .pptx to PDF + PNGs through OneDrive's Office converter (when no LibreOffice is installed).

Uploads the deck to '<DECK_DRIVE_DIR>/_render/', downloads it back with ?format=pdf, deletes the upload,
then writes deck.pdf and deck_p1.png ... next to the pptx (same outputs as render.sh).
Needs the m365-onedrive skill and a Graph token (SKILL/setup/teams in this repo).
    python3 kit/render_graph.py path/to/deck.pptx [dpi]
"""
import os
import subprocess
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.expanduser("~/.claude/skills/m365-onedrive/scripts"))
from graph_client import GraphClient  # noqa: E402
import pymupdf  # noqa: E402

pptx = os.path.abspath(sys.argv[1])
dpi = int(sys.argv[2]) if len(sys.argv) > 2 else 110
base = pptx[:-5]
folder = os.environ.get("DECK_DRIVE_DIR", "Deck Previews")
item = "https://graph.microsoft.com/v1.0/me/drive/root:/" + quote(folder + "/_render/" + os.path.basename(pptx))
auth = "Authorization: Bearer " + GraphClient().get_token()


def curl(*args):
    return subprocess.run(["curl", "-s", "-m", "300", "-H", auth, *args], check=True, capture_output=True, text=True)


curl("-X", "PUT", "-H", "Content-Type: application/octet-stream", "--data-binary", "@" + pptx, item + ":/content")
code = curl("-L", "-o", base + ".pdf", "-w", "%{http_code}", item + ":/content?format=pdf").stdout
curl("-X", "DELETE", item)
if code != "200":
    sys.exit(f"render failed: HTTP {code} (transient failures happen; rerun kit/render.sh on the pptx)")
doc = pymupdf.open(base + ".pdf")
for i, page in enumerate(doc):
    out = f"{base}_p{i + 1}.png"
    page.get_pixmap(dpi=dpi).save(out)
    print(out)
