#!/usr/bin/env python3
"""Refreshes the static copies of PUBLIC data that the members' page loads first (so it never waits for Google): library.json (bhajan list with each bhajan's reference gents/ladies key) and
history.json (speed / last sung / times sung per bhajan: the same fields the page already shows to everyone, never singers, keys or submissions).
A file is only rewritten when its content really changed (its "gen" stamp is the time of the last change).
Needs no passcode: it calls the public Apps Script actions publicIndex and publicHistory.  The GitHub Action .github/workflows/refresh-public.yml runs it every 20 minutes.
Usage:  python3 tools/refresh-public.py [library] [history]      (no argument = both)"""
import json, os, sys, urllib.request, datetime
URL = os.environ.get('EXEC_URL') or 'https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec'
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

def call(fn, args=()):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(URL, data=json.dumps({'fn': fn, 'args': list(args)}).encode(), headers={'Content-Type': 'text/plain;charset=utf-8'})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())
        except Exception as e:
            last = e
    raise last

def write_if_changed(name, payload):
    path = os.path.join(ROOT, name)
    old = None
    if os.path.exists(path):
        try: old = json.load(open(path, encoding='utf-8'))
        except Exception: old = None
    if old is not None and {k: v for k, v in old.items() if k != 'gen'} == payload:
        print(name + ': unchanged'); return
    out = dict(payload); out['gen'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    tmp = path + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path); print(name + ': updated (%d bytes)' % os.path.getsize(path))

what = [a for a in sys.argv[1:] if a in ('library', 'history')] or ['library', 'history']
rc = 0
if 'library' in what:
    r = call('publicIndex')
    items = r.get('items') if isinstance(r, dict) else None
    if not r.get('ok') or r.get('off') or not isinstance(items, list) or len(items) < 100:
        print('library: unexpected reply (ok=%s off=%s items=%s); library.json NOT changed' % (r.get('ok'), r.get('off'), len(items) if isinstance(items, list) else None)); rc = 1
    else:
        # rows: [id, title, first line, deity, language, gents key, ladies key]. The keys are the library's reference pitches (never singers' keys). A server that does not send keys yet
        # (older Code.gs) must not wipe the ones already in library.json, so those are carried over by id.
        keep = {}
        if not any('g' in x for x in items[:5]):
            try:
                for row in json.load(open(os.path.join(ROOT, 'library.json'), encoding='utf-8')).get('items', []):
                    if isinstance(row, list) and len(row) > 6: keep[row[0]] = (row[5], row[6])
            except Exception: pass
        def keys(x):
            if 'g' in x: return str(x.get('g') or ''), str(x.get('k') or '')
            return keep.get(str(x['id']), ('', ''))
        write_if_changed('library.json', {'ok': True, 'items': [[str(x['id']), str(x['t']), str(x.get('f') or ''), str(x.get('d') or ''), str(x.get('l') or '')] + list(keys(x)) for x in items]})
if 'history' in what:
    r = call('publicHistory')
    items = r.get('items') if isinstance(r, dict) else None
    if not r.get('ok') or r.get('off') or not isinstance(items, list):
        print('history: unexpected reply (ok=%s off=%s); history.json NOT changed' % (r.get('ok'), r.get('off'))); rc = 1
    else:
        write_if_changed('history.json', {'ok': True, 'lists': r.get('lists', 0), 'items': [[x['id'], x.get('s') or '', x.get('l') or '', int(x.get('n') or 0)] for x in items]})
sys.exit(rc)
