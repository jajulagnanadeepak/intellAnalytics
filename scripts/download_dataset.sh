#!/usr/bin/env bash
# Download the Night Owl dataset zip into data/raw/_archive (never overwrites an existing copy).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
URL="${DATASET_URL:-https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip}"
DEST="$ROOT/data/raw/_archive/$(basename "$URL")"
mkdir -p "$(dirname "$DEST")"
if [[ -f "$DEST" ]]; then echo "already present: $DEST"; exit 0; fi
curl -fSL --retry 3 -o "$DEST.part" "$URL" && mv "$DEST.part" "$DEST"
echo "downloaded: $DEST"; sha256sum "$DEST"
