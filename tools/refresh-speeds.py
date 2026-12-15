#!/usr/bin/env python3
"""Regenerates ../speeds.json (bhajan id -> speed in the sources' own words: Slow, Medium Slow, Medium, Medium Fast, Fast, Third Speed).
The words come from each bhajan's Notes ("Speed: Medium Fast; ..." from its source, or "Speed (Sai Rhythms reference): ..."), where the first speed listed wins,
but the Tempo column (exact words since Apps Script Version 11) wins whenever it is set. Needs the admin passcode in the environment variable BHAJAN_ADMIN_PASSCODE (never written anywhere).
Usage: python3 tools/refresh-speeds.py   then commit and push speeds.json.   Only public data (id and speed) is written."""
import json, os, re, sys, urllib.request
URL = os.environ.get('EXEC_URL') or 'https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec'
body = json.dumps({'fn': 'admin', 'args': [os.environ['BHAJAN_ADMIN_PASSCODE'], 'getAll', {}]}).encode()
o = json.loads(urllib.request.urlopen(urllib.request.Request(URL, data=body, headers={'Content-Type': 'text/plain;charset=utf-8'}, method='POST'), timeout=300).read())
if not o.get('ok'): sys.exit('refused: ' + str(o.get('error'))[:100])
VAL = {'slow': 'Slow', 'medium slow': 'Medium Slow', 'medium': 'Medium', 'medium fast': 'Medium Fast', 'fast': 'Fast', 'third speed': 'Third Speed'}
def coarse(t): return 'Slow' if t.startswith('Slow') else 'Medium' if t.startswith('Medium') else 'Fast' if t.startswith('Fast') else ''
fine = {}
for b in o['data']['all']['bhajans']:
    n = b.get('notes') or ''
    m = re.search(r'Speed \(Sai Rhythms reference\): ([^;]*)', n) or re.search(r'(?:^|; )Speed: ([^;]*)', n)
    v = VAL.get(m.group(1).split(',')[0].strip().lower(), '') if m else ''
    t = b.get('tempo') or ''
    if t in VAL.values(): v = t   # since Version 11 the Tempo column holds the exact words and is the one admins edit, so it wins; Notes only fill a blank Tempo
    if v: fine[b['id']] = v
if len(fine) < 1000: sys.exit('too few speeds (%d); speeds.json NOT changed' % len(fine))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'speeds.json')
json.dump(fine, open(out, 'w'), separators=(',', ':'), sort_keys=True)
print('speeds.json:', len(fine), 'bhajans')
