"""Tests for rouvy_to_intervals.py. Run: python3 sync/test_rouvy.py"""
import io, os, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rouvy_to_intervals as R


def g(aid, start, typ='virtual_ride', dur=3600, name='ROUVY - x'):
    return {'activityId': aid, 'startTimeLocal': start, 'activityType': {'typeKey': typ}, 'duration': dur, 'activityName': name}


def i(start, typ='VirtualRide'):
    return {'start_date_local': start.replace(' ', 'T'), 'type': typ}


def test_picks_virtual_ride_missing_in_intervals():
    assert [a['activityId'] for a in R.pick([g(1, '2026-12-10 19:23:10')], [])] == [1]


def test_skips_ride_already_in_intervals_within_3_minutes():
    assert R.pick([g(1, '2026-12-10 19:23:10')], [i('2026-12-10 19:25:00')]) == []


def test_keeps_ride_when_intervals_has_other_session_5_minutes_away():
    assert len(R.pick([g(1, '2026-12-10 19:23:10')], [i('2026-12-10 19:29:00')])) == 1


def test_ignores_garmin_device_sessions():
    # rides, runs and swims recorded on the watch reach Intervals by themselves
    assert R.pick([g(1, '2026-12-10 06:00:00', 'road_biking'), g(2, '2026-12-10 07:00:00', 'running')], []) == []


def test_ignores_short_rides():
    assert R.pick([g(1, '2026-12-10 19:23:10', dur=300)], []) == []


def test_ignores_empty_intervals_rows():
    # Strava-hidden rows come back with no type and no time
    assert len(R.pick([g(1, '2026-12-10 19:23:10')], [{'start_date_local': None, 'type': None}])) == 1


def test_fit_from_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('25355367069_ACTIVITY.fit', b'FITDATA')
    assert R.fit_from(buf.getvalue()) == ('25355367069_ACTIVITY.fit', b'FITDATA')


def test_fit_from_plain_file():
    assert R.fit_from(b'\x0e\x10FIT')[1] == b'\x0e\x10FIT'


def test_multipart_has_file_part():
    body, ctype = R.multipart('a.fit', b'DATA')
    b = ctype.split('boundary=')[1].encode()
    assert ctype.startswith('multipart/form-data') and body.startswith(b'--' + b) and b'filename="a.fit"' in body and b'DATA' in body


def test_run_uploads_each_and_keeps_going_after_a_failure():
    sent = []

    def up(name, data, a):
        if a['activityId'] == 1:
            raise RuntimeError('network')
        sent.append(a['activityId'])
    n = R.run([g(1, '2026-12-01 20:07:29'), g(2, '2026-12-03 19:36:43')], [], lambda a: ('x.fit', b'D'), up)
    assert n == 1 and sent == [2]


if __name__ == '__main__':
    bad = 0
    for k, f in sorted(globals().items()):
        if k.startswith('test_'):
            try:
                f(); print('ok  ', k)
            except Exception as e:
                bad += 1; print('FAIL', k, type(e).__name__, e)
    print('%d failed' % bad)
    sys.exit(1 if bad else 0)
