#!/usr/bin/env python3
"""25.12.2026: two runs in one hour are two sessions; a Garmin twin a minute off is not a new one. Run: python3 sync/test_same_hour.py"""
import contextlib, datetime as dt, io, json, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build as B, garmin_sync as G, geoid_to_garmin as GE, intervals_sync as m, morning_notify as M, post_notify as P

ok = 0
D = dt.date.today().isoformat()
m.time.sleep = lambda s: None
m.C = {'INTERVALS_API_KEY': 'x', 'INTERVALS_ATHLETE_ID': 'i1'}

# garmin_fill: the ride Intervals has at 06:19:53 starts at 06:18:57 in Garmin -> same ride; the one at 12:00 is new
G.token = lambda: 't'
g = lambda t, k='cycling': {'activityType': {'typeKey': k}, 'startTimeLocal': D + ' ' + t, 'duration': 3000, 'movingDuration': 3000, 'activityId': 1}
G.get = lambda tok, p: [g('06:18:57'), g('12:00:00')]
fill = m.garmin_fill
r = fill(D, D, {D + 'T06:19:53'})
assert [x['start_date_local'][11:16] for x in r] == ['12:00'], r; ok += 1

# rows, laps, kcal: the first keeps "HH", the next one in that hour gets "HH:MM"
ACTS = [{'id': i, 'type': 'Run', 'start_date_local': D + 'T' + t, 'moving_time': s, 'distance': k, 'average_speed': 3} for i, t, s, k in
        (('i2', '09:38:51', 605, 1864), ('i1', '09:29:28', 506, 1497), ('i3', '10:05:00', 900, 3000))]
def route(req, timeout=None):
    u = req.full_url
    if '/activities' in u: b = ACTS
    elif '/wellness' in u: b = [{'id': D, 'ctl': 1, 'atl': 1}]
    elif '/streams' in u: b = []
    elif '/activity/' in u: b = {'calories': 100, 'icu_intervals': [{'type': 'WORK', 'elapsed_time': 90}]}
    else: b = {}
    return io.BytesIO(json.dumps(b).encode())
m.urllib.request.urlopen = route
m.garmin_fill = lambda *a: []
os.environ['TEMPS_CACHE'] = os.devnull
sys.argv = ['x', '3']; buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    m.main()
o = json.loads(buf.getvalue().strip().split('\n')[-1])
ks = [B.key(x) for x in o['acts']]
assert ks == [D + ' 09|R', D + ' 09:38|R', D + ' 10|R'], ks; ok += 1
assert sorted(o['laps']) == sorted(o['kcal']) == sorted(k[5:] for k in ks), o['laps']; ok += 1

# build: blanks keep the known value only for the same session, never from another one under the same key
a = '2026-12-25 09|R|0|brick|Running|10|1.9|9|9|150|325||0.73|||22.3|100|'
assert B.merge_row(a, '2026-12-25 09|R|0|brick|Running|10|1.9|9|9|150|325|||||22.3|100|') == a; ok += 1
b = '2026-12-25 09|R|0|brick|Running|8|1.5|4|5|143|338|||||22.3|100|'
assert B.merge_row(a, b) == b; ok += 1

# notifications: both sessions are seen, hours still work, the brick already sent is not sent again
rows = ['2026-12-25 06|B|0|long_int|Morning Ride|158|60.4|1149|179|145||210|0.82|1.45|24.8|16.4|56|260', b, a.replace(' 09|', ' 09:38|')]
data = {'docs': {'data/acts': {'rows': rows}}, 'cols': {}}
assert [x['hour'] for x in M.acts(data)] == [6, 9, 9]; ok += 1
S = P.sessions(data)
assert [s['key'][11:] for s in S] == ['06|B', '09|R', '09:38|R'] and S[2]['start'].minute == 38, S; ok += 1
assert P.sid('2026-12-25 09:38|R') == '2026-12-25_09:38_R' and P.sid('2026-12-25 09|R') == '2026-12-25_09_R'; ok += 1
U = P.units(S)
assert len(U) == 1 and U[0]['key'] == '2026-12-25 09|R' and len(U[0]['members']) == 3; ok += 1

# the Mac job waits for the network after a boot, but an HTTP answer (401) is not a network problem
seq = [urllib.error.URLError('dns'), urllib.error.URLError('dns'), 'ok']; waits = []
def f():
    x = seq.pop(0)
    if isinstance(x, Exception): raise x
    return x
assert GE.when_online(f, sleep=waits.append) == 'ok' and len(waits) == 2; ok += 1
seq = [urllib.error.HTTPError('u', 401, 'x', {}, None)]
try:
    GE.when_online(f, sleep=waits.append); assert False
except urllib.error.HTTPError:
    assert len(waits) == 2; ok += 1
print('ok', ok)
