"""Tests for geoid_to_garmin.py. Run: python3 sync/test_geoid.py"""
import gzip, os, sys, tempfile, json
sys.path.insert(0, os.path.dirname(__file__))
import geoid_to_garmin as G


def ride(i, dev='GEOID CC700P_33406', t='Ride', sec=3600):
    return {'id': i, 'type': t, 'device_name': dev, 'moving_time': sec, 'start_date_local': '2026-12-10T18:00:00'}


def test_picks_only_new_geoid_rides():
    acts = [ride('a'), ride('b', dev='Garmin Edge 530'), ride('c', t='Run'), ride('d'), ride('e', sec=30)]
    assert [a['id'] for a in G.pick(acts, {'d'})] == ['a']


def test_virtual_and_gravel_rides_count():
    acts = [ride('v', t='VirtualRide'), ride('g', t='GravelRide')]
    assert [a['id'] for a in G.pick(acts, set())] == ['v', 'g']


def test_fit_bytes_unzips_gzip():
    raw = b'\x0e\x20\x00\x00\x00\x00\x00\x00.FITdata'
    assert G.fit_bytes(gzip.compress(raw)) == raw
    assert G.fit_bytes(raw) == raw


def test_fit_bytes_rejects_non_fit():
    try:
        G.fit_bytes(b'<html>nope</html>')
    except ValueError:
        return
    raise AssertionError('expected ValueError')


def test_state_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 's.json')
        assert G.load_done(p) == set()
        G.save_done(p, {'x', 'y'})
        assert G.load_done(p) == {'x', 'y'}
        assert json.load(open(p))['done'] == ['x', 'y']


def test_run_uploads_marks_done_and_skips_duplicates():
    sent = []

    def upload(path, act):
        sent.append(act['id'])
        if act['id'] == 'dup':
            raise G.Duplicate()

    with tempfile.TemporaryDirectory() as d:
        st = os.path.join(d, 's.json')
        n = G.run([ride('a'), ride('dup'), ride('old')], {'old'}, lambda a: b'\x0e\x20\x00\x00\x00\x00\x00\x00.FITx', upload, st)
        assert sent == ['a', 'dup'], sent
        assert n == 1
        assert G.load_done(st) == {'a', 'dup', 'old'}


def test_run_keeps_going_and_does_not_mark_failures():
    def upload(path, act):
        if act['id'] == 'bad':
            raise RuntimeError('network')

    with tempfile.TemporaryDirectory() as d:
        st = os.path.join(d, 's.json')
        n = G.run([ride('bad'), ride('ok')], set(), lambda a: b'\x0e\x20\x00\x00\x00\x00\x00\x00.FITx', upload, st)
        assert n == 1
        assert G.load_done(st) == {'ok'}


class AuthErr(Exception):
    pass
AuthErr.__name__ = 'GarminConnectAuthenticationError'


def test_is_auth_error():
    assert G.is_auth_error(AuthErr('Username and password are required'))
    assert not G.is_auth_error(ConnectionError('offline'))


def test_login_alert_once_per_failure_streak():
    sent = []
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.json')
        G.login_alert(False, p, sent.append)
        G.login_alert(False, p, sent.append)
        assert len(sent) == 1 and 'Garmin' in sent[0]['title']
        G.login_alert(True, p, sent.append)      # login works again: streak over
        G.login_alert(False, p, sent.append)
        assert len(sent) == 2


def test_login_alert_retries_when_send_fails():
    calls = []
    def bad(m):
        calls.append(m); raise RuntimeError('push down')
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.json')
        G.login_alert(False, p, bad)
        G.login_alert(False, p, bad)
        assert len(calls) == 2


def test_daily_check_due():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.json')
        assert G.check_due(p, '2026-12-12')
        G.mark_checked(p, '2026-12-12')
        assert not G.check_due(p, '2026-12-12')
        assert G.check_due(p, '2026-12-13')



def test_pick_skips_the_copy_garmin_sent_back():
    a = {'id': 'i1', 'type': 'Ride', 'device_name': 'GEOID CC700P', 'moving_time': 3600, 'source': 'OAUTH_CLIENT'}
    b = dict(a, id='i2', source='GARMIN_CONNECT')
    assert [x['id'] for x in G.pick([a, b], set())] == ['i1']


def _ride(id, src, start='2026-12-12T06:24:01', km=83742.04, sec=10865, dev='GEOID CC700P_33406'):
    return {'id': id, 'type': 'Ride', 'source': src, 'device_name': dev, 'start_date_local': start,
            'distance': km, 'moving_time': sec}


def test_copies_finds_garmins_copy_of_an_uploaded_ride():
    orig, copy = _ride('i1', 'OAUTH_CLIENT'), _ride('i2', 'GARMIN_CONNECT')
    assert [a['id'] for a in G.copies([orig, copy], {'i1'})] == ['i2']


def test_copies_leaves_rides_we_did_not_upload():
    orig, copy = _ride('i1', 'OAUTH_CLIENT'), _ride('i2', 'GARMIN_CONNECT')
    assert G.copies([orig, copy], set()) == []


def test_copies_needs_same_start_distance_and_device():
    orig = _ride('i1', 'OAUTH_CLIENT')
    other_start = _ride('i2', 'GARMIN_CONNECT', start='2026-12-12T07:24:01')
    other_km = _ride('i3', 'GARMIN_CONNECT', km=60000)
    watch = _ride('i4', 'GARMIN_CONNECT', dev='Garmin Forerunner 570')
    assert G.copies([orig, other_start, other_km, watch], {'i1'}) == []


def test_copies_never_returns_the_original():
    a, b = _ride('i1', 'OAUTH_CLIENT'), _ride('i2', 'OAUTH_CLIENT')
    assert G.copies([a, b], {'i1', 'i2'}) == []


def test_remove_copies_deletes_and_keeps_going_after_a_failure():
    orig = _ride('i1', 'OAUTH_CLIENT')
    c1, c2 = _ride('i2', 'GARMIN_CONNECT'), _ride('i3', 'GARMIN_CONNECT')
    gone = []

    def delete(a):
        if a['id'] == 'i2':
            raise RuntimeError('network')
        gone.append(a['id'])
    assert G.remove_copies([orig, c1, c2], {'i1'}, delete) == 1
    assert gone == ['i3']

if __name__ == '__main__':
    bad = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'):
            try:
                f(); print('ok', k)
            except Exception as e:
                bad += 1; print('FAIL', k, type(e).__name__, e)
    sys.exit(1 if bad else 0)
