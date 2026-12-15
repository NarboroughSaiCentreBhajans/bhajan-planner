#!/usr/bin/env python3
"""Builds lyrics/xx.json (xx = first two hex digits of the bhajan id) so the members' page can show lyrics instantly from static files.
Only public data goes in: id -> [lyrics, meaning] for bhajans that are NOT ticked "Hide from the public Lyrics page".
Source (either one):
  --admin   reads everything with the admin passcode from env BHAJAN_ADMIN_PASSCODE (never written anywhere), keeps only the public fields;
  default   uses the public 'publicLyricsBulk' endpoint (needs the newer Code.gs deployed; no passcode needed - this is what the GitHub Action uses).
Writes only files that changed. Run from anywhere, then commit lyrics/."""
import json, os, sys, urllib.request, time, hashlib
URL = os.environ.get('EXEC_URL') or 'https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec'
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, '..', 'lyrics')

def call(fn, args):
    req = urllib.request.Request(URL, data=json.dumps({'fn': fn, 'args': args}).encode(), headers={'Content-Type': 'text/plain;charset=utf-8'})
    return json.loads(urllib.request.urlopen(req, timeout=300).read())

def from_admin():
    pc = os.environ.get('BHAJAN_ADMIN_PASSCODE')
    if not pc: sys.exit('BHAJAN_ADMIN_PASSCODE is not set')
    r = call('admin', [pc, 'getAll', {}])
    if not r.get('ok'): sys.exit('admin call failed: ' + str(r.get('error')))
    return {b['id']: [b.get('lyrics') or '', b.get('meaning') or ''] for b in r['data']['all']['bhajans'] if b.get('id') and b.get('title') and not b.get('publicHidden')}

def from_public():
    out, off = {}, 0
    while True:
        r = call('publicLyricsBulk', [off, 400])
        if not r.get('ok'):
            print('publicLyricsBulk is not available on the server yet (' + str(r.get('error')) + '); lyrics/ left as it is'); sys.exit(0)
        for i, l, m in r['items']: out[i] = [l or '', m or '']
        if r.get('next') is None: break
        off = r['next']
    return out

data = from_admin() if '--admin' in sys.argv else from_public()
if len(data) < 500: sys.exit('suspiciously few bhajans (%d); nothing written' % len(data))
shards = {}
for i, v in data.items():
    if not (len(i) > 3 and i[:2] == 'b_'): continue
    shards.setdefault(i[2:4].lower(), {})[i] = v
os.makedirs(OUT, exist_ok=True)
changed = 0
keep = set()
for k, d in shards.items():
    keep.add(k + '.json')
    txt = json.dumps(d, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    p = os.path.join(OUT, k + '.json')
    if not os.path.exists(p) or open(p, encoding='utf-8').read() != txt:
        open(p, 'w', encoding='utf-8').write(txt); changed += 1
for f in os.listdir(OUT):
    if f.endswith('.json') and f not in keep: os.remove(os.path.join(OUT, f)); changed += 1
print('bhajans: %d, shards: %d, files changed: %d' % (len(data), len(shards), changed))
