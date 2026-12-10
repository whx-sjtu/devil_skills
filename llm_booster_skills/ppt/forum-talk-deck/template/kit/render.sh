#!/bin/bash
# Render a .pptx to PDF + PNG previews (one PNG per slide).
#   kit/render.sh path/to/deck.pptx [dpi]
# Outputs next to the pptx: deck.pdf, deck_p1.png, deck_p2.png, ...
# Safe to run in parallel: each call uses its own LibreOffice profile.
# LibreOffice: $SOFFICE, else soffice on PATH, else /tmp/lo/soffice (a no-root extract). Without any of them it
# renders through OneDrive's Office converter (render_graph.py), which is also closest to PowerPoint.
set -euo pipefail
PPTX=$(readlink -f "$1"); DPI=${2:-110}
SOFFICE=${SOFFICE:-$(command -v soffice || echo /tmp/lo/soffice)}
[ -x "$SOFFICE" ] || exec python3 "$(dirname "$(readlink -f "$0")")/render_graph.py" "$PPTX" "$DPI"
DIR=$(dirname "$PPTX"); BASE=$(basename "$PPTX" .pptx)
PROFILE=$(mktemp -d /tmp/soffice_prof_XXXXXX)
trap 'rm -rf "$PROFILE"' EXIT
SOFFICE_HOME="$PROFILE/home" timeout 300 "$SOFFICE" -env:UserInstallation=file://$PROFILE \
  --headless --convert-to pdf --outdir "$DIR" "$PPTX" 2>&1 | grep -v "Could not find" || true
[ -f "$DIR/$BASE.pdf" ] || { echo "render failed: no $DIR/$BASE.pdf" >&2; exit 1; }
python3 - "$DIR/$BASE.pdf" "$DPI" <<'PY' 2>/dev/null
import sys, pymupdf
pdf, dpi = sys.argv[1], int(sys.argv[2])
d = pymupdf.open(pdf)
for i, page in enumerate(d):
    out = pdf[:-4] + f"_p{i+1}.png"
    page.get_pixmap(dpi=dpi).save(out)
    print(out)
PY
