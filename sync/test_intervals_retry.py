#!/usr/bin/env python3
"""get() retries short network errors instead of dropping the whole sync. Run: python3 sync/test_intervals_retry.py"""
import io, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intervals_sync as m

m.time.sleep = lambda s: None
m.C = {'INTERVALS_API_KEY': 'x', 'INTERVALS_ATHLETE_ID': 'i1'}


def fake(seq):
    calls = []
    def op(req, timeout=None):
        calls.append(1)
        r = seq[len(calls) - 1]
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r.encode())
    m.urllib.request.urlopen = op
    return calls


def http(code):
    return urllib.error.HTTPError('u', code, 'x', {}, None)


ok = 0
c = fake([urllib.error.URLError(ConnectionResetError(54, 'reset')), TimeoutError('t'), '{"a":1}'])
assert m.get('https://x/api/v1/a') == {'a': 1} and len(c) == 3; ok += 1

c = fake([http(503), '[1]'])
assert m.get('https://x/api/v1/a') == [1] and len(c) == 2; ok += 1

c = fake([TimeoutError('t')] * 3)
try:
    m.get('https://x/api/v1/a'); assert False
except SystemExit:
    assert len(c) == 3; ok += 1

c = fake([http(404)])
try:
    m.get('https://x/api/v1/a'); assert False
except SystemExit:
    assert len(c) == 1; ok += 1

# one session's detail call keeps failing: the sync still prints every row (detail fields empty, no laps for it)
import contextlib, json
ACTS = [{'id': 'i1', 'type': 'VirtualRide', 'start_date_local': '2026-12-15T22:00:00', 'moving_time': 4260, 'trainer': True,
         'distance': 29200, 'icu_training_load': 70},
        {'id': 'i2', 'type': 'Run', 'start_date_local': '2026-12-14T19:00:00', 'moving_time': 3300, 'distance': 10400,
         'icu_training_load': 49, 'average_speed': 3.1}]
WELL = [{'id': '2026-12-15', 'ctl': 68.7, 'atl': 68.9}]


def route(req, timeout=None):
    u = req.full_url
    if '/activity/i1' in u:
        raise TimeoutError('t')
    if '/activity/i2/streams' in u:
        return io.BytesIO(b'[]')
    if '/activity/i2' in u:
        body = {'icu_efficiency_factor': 1.5, 'icu_intervals': [{'type': 'WORK', 'elapsed_time': 90}]}
    elif '/activities' in u:
        body = ACTS
    elif '/wellness' in u:
        body = WELL
    else:
        body = {}
    return io.BytesIO(json.dumps(body).encode())


m.urllib.request.urlopen = route
m.garmin_fill = lambda *a: []
buf = io.StringIO()
sys.argv = ['x', '3']
with contextlib.redirect_stdout(buf):
    try:
        m.main()
    except SystemExit:
        pass
out = json.loads(buf.getvalue().strip().split('\n')[-1])
assert out['ok'], out
assert len(out['acts']) == 2 and any('|B|' in r for r in out['acts']), out['acts']
assert not any(k.endswith('|B') for k in out['laps']) and any(k.endswith('|R') for k in out['laps']), out['laps']
ok += 1

print('ok', ok)
