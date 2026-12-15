#!/usr/bin/env python3
"""RUN ONLY AFTER the new Code.gs (cleanTempo_ with Medium Slow / Medium Fast / Third Speed, features.fineSpeed) is deployed as a new version.
Copies the finer speed words from ../speeds.json into the sheet's Tempo column through setSpeed (only where the sheet value differs). An old server would
blank them, so the script refuses to run unless getAll reports features.fineSpeed. Needs BHAJAN_ADMIN_PASSCODE in the environment."""
import json, os, sys, time, urllib.request
URL = os.environ.get('EXEC_URL') or 'https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec'
def call(action, p, tries=6):
    body = json.dumps({'fn': 'admin', 'args': [os.environ['BHAJAN_ADMIN_PASSCODE'], action, p]}).encode()
    for k in range(tries):   # network hiccups (SSL EOF, timeouts, 5xx) are retried with a growing pause; setSpeed is idempotent
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(URL, data=body, headers={'Content-Type': 'text/plain;charset=utf-8'}, method='POST'), timeout=180).read())
        except Exception as e:
            if k == tries - 1: raise
            print('  retry %d after %s' % (k + 1, type(e).__name__), flush=True); time.sleep(3 * 2 ** k)
o = call('getAll', {})
if not o.get('ok'): sys.exit('refused')
if not (o['data']['all'].get('features') or {}).get('fineSpeed'): sys.exit('The new Code.gs is not deployed yet (features.fineSpeed missing). Nothing changed.')
fine = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'speeds.json')))
todo = [(b['id'], fine[b['id']]) for b in o['data']['all']['bhajans'] if fine.get(b['id']) and b.get('tempo') != fine[b['id']]]
print(len(todo), 'speeds to update', flush=True)
import threading, concurrent.futures as cf
THREADS = int(os.environ.get('THREADS') or 4)   # the server serialises writes with a lock, so a few threads is plenty
done = [0]; failed = []; mu = threading.Lock()
def one(item):
    bid, t = item
    for k in range(6):
        try:
            r = call('setSpeed', {'id': bid, 'tempo': t}, tries=3)
            if r.get('ok'): break
            if r.get('auth'): return 'auth'
            err = str(r.get('error'))[:80]
        except Exception as e:
            err = type(e).__name__
        time.sleep(3 * 2 ** k)
    else:
        with mu: failed.append((bid, err))
        return None
    with mu:
        done[0] += 1
        if done[0] % 50 == 0: print(done[0], 'done', flush=True)
with cf.ThreadPoolExecutor(THREADS) as ex: list(ex.map(one, todo))
print('Done. updated %d, failed %d %s' % (done[0], len(failed), failed[:5]), flush=True)
