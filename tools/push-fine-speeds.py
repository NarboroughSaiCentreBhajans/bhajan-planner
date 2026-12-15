#!/usr/bin/env python3
"""RUN ONLY AFTER the new Code.gs (cleanTempo_ with Medium Slow / Medium Fast / Third Speed, features.fineSpeed) is deployed as a new version.
Copies the finer speed words from ../speeds.json into the sheet's Tempo column through setSpeed (only where the sheet value differs). An old server would
blank them, so the script refuses to run unless getAll reports features.fineSpeed. Needs BHAJAN_ADMIN_PASSCODE in the environment."""
import json, os, sys, time, urllib.request
URL = os.environ.get('EXEC_URL') or 'https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec'
def call(action, p):
    body = json.dumps({'fn': 'admin', 'args': [os.environ['BHAJAN_ADMIN_PASSCODE'], action, p]}).encode()
    return json.loads(urllib.request.urlopen(urllib.request.Request(URL, data=body, headers={'Content-Type': 'text/plain;charset=utf-8'}, method='POST'), timeout=120).read())
o = call('getAll', {})
if not o.get('ok'): sys.exit('refused')
if not (o['data'].get('features') or {}).get('fineSpeed'): sys.exit('The new Code.gs is not deployed yet (features.fineSpeed missing). Nothing changed.')
fine = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'speeds.json')))
todo = [(b['id'], fine[b['id']]) for b in o['data']['all']['bhajans'] if fine.get(b['id']) and b.get('tempo') != fine[b['id']]]
print(len(todo), 'speeds to update')
for i, (bid, t) in enumerate(todo):
    r = call('setSpeed', {'id': bid, 'tempo': t})
    if not r.get('ok') or (r.get('data') or {}).get('tempo') != t: sys.exit('stopped at %s: %s' % (bid, str(r)[:120]))
    if i % 100 == 99: print(i + 1, 'done'); time.sleep(1)
print('Done.')
