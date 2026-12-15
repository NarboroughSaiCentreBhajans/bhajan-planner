#!/usr/bin/env bash
# Regenerates ../library.json (and ../history.json) from the live Apps Script public calls. Kept for convenience: it simply runs refresh-public.py,
# which only keeps public fields, refuses to overwrite a file with an empty/odd reply, and only rewrites a file when it really changed.
# Needs python3. Run from anywhere:  tools/refresh-library.sh   then commit and push. (The GitHub Action does the same every 20 minutes.)
set -euo pipefail
exec python3 "$(cd "$(dirname "$0")" && pwd)/refresh-public.py" "$@"
