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

print('ok', ok)
