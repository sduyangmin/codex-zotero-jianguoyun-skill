#!/bin/bash
# zotero_attach_pdf.sh - Download arXiv PDF and attach to Zotero item/collection.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "${SCRIPT_DIR}/zotero_attach_pdf.py" "$@"
