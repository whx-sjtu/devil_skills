"""Publish a merged deck as a new numbered version to OneDrive and print the links.

    python3 tools/publish.py My-Talk-wip.pptx v34
      -> uploads <DECK_DRIVE_DIR>/My-Talk-wip-v34.pptx and .pdf (the pdf next to the pptx, if present)

Every change gets a new version: never overwrite one the owner may have open (OneDrive answers 423 Locked),
and old links keep showing what they showed. Simple PUT, so each file must be under 4 MB.
Needs the m365-onedrive skill and a Graph token (SKILL/setup/teams in this repo).
"""
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

sys.path.insert(0, os.path.expanduser("~/.claude/skills/m365-onedrive/scripts"))
from graph_client import GraphClient, _ssl_context  # noqa: E402

G = "https://graph.microsoft.com/v1.0"
FOLDER = os.environ.get("DECK_DRIVE_DIR", "Deck Previews")


def upload(local, name, tok):
    dest = FOLDER + "/" + name
    req = urllib.request.Request(f"{G}/me/drive/root:/{quote(dest)}:/content?@microsoft.graph.conflictBehavior=replace",
                                 data=open(local, "rb").read(), method="PUT",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/octet-stream"})
    try:
        r = json.load(urllib.request.urlopen(req, context=_ssl_context(), timeout=120))
        print("OK", name, r.get("size"), r.get("webUrl"))
    except urllib.error.HTTPError as e:
        print("ERR", name, e.code)


def main():
    pptx, tag = os.path.abspath(sys.argv[1]), sys.argv[2]
    base = os.path.basename(pptx)[:-5]
    tok = GraphClient().get_token()
    for ext in (".pptx", ".pdf"):
        local = pptx[:-5] + ext
        if os.path.exists(local):
            upload(local, f"{base}-{tag}{ext}", tok)


if __name__ == "__main__":
    main()
