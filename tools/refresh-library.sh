#!/usr/bin/env bash
# Regenerates ../library.json from the live Apps Script publicIndex call (the same public data the page used to fetch on every visit).
# It only keeps the public fields id, t (title), f (first line), d (deity), l (language), and refuses to overwrite the file with an
# empty/odd response. Needs curl and node. Run from anywhere:  tools/refresh-library.sh   then commit and push library.json.
set -euo pipefail
EXEC_URL="$(printenv EXEC_URL || echo https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec)"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/../library.json"
TMP="$(mktemp)"; trap 'rm -f "$TMP" "$TMP.out"' EXIT
curl -fsSL --max-time 120 -H 'Content-Type: text/plain;charset=utf-8' --data '{"fn":"publicIndex","args":[]}' "$EXEC_URL" -o "$TMP"
node - "$TMP" "$TMP.out" <<'JS'
const fs = require('fs');
const r = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
if (!r || r.ok !== true || r.off || !Array.isArray(r.items) || r.items.length < 100) { console.error('Unexpected publicIndex reply (ok=' + (r && r.ok) + ', off=' + (r && r.off) + ', items=' + (r && r.items && r.items.length) + '). library.json NOT changed.'); process.exit(1); }
const items = r.items.map(x => ({ id: String(x.id), t: String(x.t), f: String(x.f || ''), d: String(x.d || ''), l: String(x.l || '') }));
fs.writeFileSync(process.argv[3], JSON.stringify({ ok: true, items }));
console.log('library.json: ' + items.length + ' bhajans');
JS
mv "$TMP.out" "$OUT"
ls -l "$OUT"
