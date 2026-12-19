"""Tests for morning_notify.py (run: python3 sync/test_morning.py)."""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import morning_notify as M

TODAY = dt.date(2026, 12, 11)


def snap(days=70, hrv=None, rhr=None, sl=None, garmin=None, fix=None, ctl=60, atl=60):
    """Snapshot like site/data.json: wellness rows YYYY-MM-DD|ctl|atl|hrv|rhr|sleepH|score|weight|vo2."""
    rows = []
    for i in range(days, -1, -1):
        d = TODAY - dt.timedelta(days=i)
        h = (hrv or {}).get(i, 48 if i % 2 else 52)
        r = (rhr or {}).get(i, 54)
        s = (sl or {}).get(i, 7.5)
        rows.append('%s|%s|%s|%s|%s|%s|85||' % (d.isoformat(), ctl, atl, h, r, s))
    data = {'docs': {'data/well': {'rows': [';'.join(rows)]}, 'fix/main': {'sleep': fix or {}}}, 'cols': {'inc': []}}
    g = {'d': garmin if garmin is not None else {TODAY.isoformat(): {'sleepH': 7.5, 'today': True}}}
    return data, g


def test_clean_day_allows_quality():
    r = M.ready(*snap(), TODAY)
    assert r['score'] == 100 and r['todo'] == 'מוכן לאימון איכות', r


def test_hrv_low_and_rhr_high_caps_at_45():
    data, g = snap(hrv={i: 35 for i in range(7)}, rhr={0: 62, 1: 62})
    r = M.ready(data, g, TODAY)
    assert r['score'] <= 45 and r['todo'] == 'מוכנות נמוכה: שני דגלים יחד', r


def test_planned_build_tsb_is_not_penalised():
    r = M.ready(*snap(ctl=95, atl=123), TODAY)  # TSB -28, ACWR 1.29: inside the protocol build range -10..-30
    assert r['score'] == 100 and not r['why'], r


def test_tsb_below_minus_30_still_penalised():
    r = M.ready(*snap(ctl=95, atl=130), TODAY)  # TSB -35
    assert 'עייפות (TSB)' in r['why'] and r['score'] <= 74, r


def test_baseline_excludes_current_week():
    # a 7-day HRV dip must not pull its own baseline down
    DM, _ = M.days(*snap(hrv={i: 30 for i in range(7)}))
    r = DM[TODAY.isoformat()]
    assert abs(r['bm'] - 50) < 0.6, r['bm']


def test_rhr_rise_this_week_is_seen_against_older_base():
    DM, _ = M.days(*snap(rhr={i: 60 for i in range(6)}))
    assert abs(DM[TODAY.isoformat()]['rb'] - 54) < 0.01


def test_rhr_high_one_day_is_not_a_flag():
    r = M.ready(*snap(rhr={0: 62}), TODAY)
    assert r['score'] > 74 and 'דופק מנוחה ▲' in r['why'], r


def test_two_short_nights_cap_at_64():
    data, g = snap(sl={0: 5.5, 1: 5.4}, garmin={TODAY.isoformat(): {'sleepH': 5.5}})
    r = M.ready(data, g, TODAY)
    assert r['score'] <= 64 and r['todo'] == 'מוכן לאימון רגיל, פחות לעצימות', r


def test_sleep_fix_overrides_watch():
    data, g = snap(sl={0: 5.0, 1: 5.0}, garmin={TODAY.isoformat(): {'sleepH': 5.0}}, fix={TODAY.isoformat(): 7.5})
    r = M.ready(data, g, TODAY)
    assert not any('שינה קצרה' in w for w in r['why']), r


def test_no_sleep_today_means_not_awake_yet():
    data, g = snap(garmin={})
    assert M.message(data, g, TODAY, last=None) is None


def test_only_once_per_day():
    data, g = snap()
    assert M.message(data, g, TODAY, last=None)
    assert M.message(data, g, TODAY, last=TODAY.isoformat()) is None


def test_message_text():
    data, g = snap(sl={0: 5.5, 1: 5.4}, garmin={TODAY.isoformat(): {'sleepH': 5.5}})
    m = M.message(data, g, TODAY, last=None)
    assert m['title'].startswith('מוכנות ') and 'שינה 5:30' in m['body'] and 'שינה קצרה 2 לילות' in m['body'], m



def test_deliver_ok_if_any_channel_works():
    def bad(m): raise OSError('down')
    sent = []
    assert M.deliver({'title': 't', 'body': 'b'}, [bad, sent.append]) is True and sent


def test_deliver_false_when_all_fail():
    def bad(m): raise OSError('down')
    assert M.deliver({'title': 't', 'body': 'b'}, [bad]) is False


def test_webpush_payload_has_title_body_url():
    import json
    p = json.loads(M.push_payload({'title': 'מוכנות 90', 'body': 'x'}))
    assert p['title'] == 'מוכנות 90' and p['body'] == 'x' and p['url'].startswith('https://'), p


def test_vapid_key_matches_its_public_key():
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization as S
    except ImportError:
        return
    import base64
    k = ec.generate_private_key(ec.SECP256R1())
    raw = base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, 'big')).rstrip(b'=').decode()
    pub = lambda key: key.public_key().public_bytes(S.Encoding.X962, S.PublicFormat.UncompressedPoint)
    assert pub(M.vapid_key(raw)) == pub(k)


def weeks_of(sport, virt, cat, mins, hour, day=TODAY, n=8):
    """One session on the same weekday for n past weeks, as data/acts rows."""
    return ['%s %02d|%s|%d|%s|x|%d|10|0|50|140|300||0.8|||20|80|' % ((day - dt.timedelta(days=7 * k)).isoformat(), hour, sport, virt, cat, mins)
            for k in range(1, n + 1)]


def acts_data(rows):
    return {'docs': {'data/acts': {'rows': rows}}, 'cols': {'inc': []}}


def test_plan_from_same_weekday():
    p = M.plan(acts_data(weeks_of('R', 0, 'intervals', 60, 18)), TODAY)
    assert [(x['sp'], x['cat'], x['hour']) for x in p] == [('R', 'intervals', 18)], p


def test_no_session_suggestion_in_push():
    assert not hasattr(M, 'plan_line')


def test_plan_ignores_one_off_sessions():
    p = M.plan(acts_data(weeks_of('B', 1, 'endur', 60, 19, n=1)), TODAY)
    assert not [x for x in p if x['sp'] == 'B'], p


def test_load_line_only_when_out_of_range():
    data, g = snap()
    DM, _ = M.days(data, g)
    assert M.load_line(DM, TODAY.isoformat()) == ''
    for r in DM.values():
        r['atl'], r['tsb'], r['acwr'] = 84, -24, 1.4
    assert 'ACWR 1.40' in M.load_line(DM, TODAY.isoformat())


def test_weather_only_for_outdoor_sessions():
    out = M.plan(acts_data(weeks_of('R', 0, 'easy', 60, 18)), TODAY)
    assert '28°' in M.weather_line(out, lambda h: 28.4) and 'חם' in M.weather_line(out, lambda h: 28.4)
    home = M.plan(acts_data(weeks_of('B', 1, 'endur', 60, 19)), TODAY)
    assert M.weather_line(home, lambda h: 28.4) == ''


def test_reminders_long_session_and_run():
    long_ride = M.plan(acts_data(weeks_of('B', 0, 'long_ride', 150, 8)), TODAY)
    assert 'פחמימות' in M.reminder_line(long_ride) and 'אכילס' not in M.reminder_line(long_ride)
    run = M.plan(acts_data(weeks_of('R', 0, 'easy', 60, 18)), TODAY)
    assert 'אכילס' in M.reminder_line(run)


def test_title_has_countdown():
    m = M.message(*snap(), TODAY, last=None)
    assert 'עוד 49 ימים' in m['title'], m


def test_plan_hour_follows_recent_weeks():
    rows = weeks_of('R', 0, 'long', 90, 6, n=8)[2:] + weeks_of('R', 0, 'long', 90, 16, n=2)
    p = M.plan(acts_data(rows), TODAY)
    assert p[0]['hour'] == 16, p


def test_record_keeps_the_newest_of_each_kind():
    import json, tempfile
    path = os.path.join(tempfile.mkdtemp(), 'push.json')
    for i in range(35):
        M.record('post', {'title': 't%d' % i, 'body': 'b', 'keys': ['k%d' % i]}, path, at='2026-12-12T%02d:00' % (i % 24))
    M.record('morning', {'title': 'm', 'body': 'line1\nline2'}, path, at='2026-12-12T07:00')
    d = json.load(open(path))
    assert len(d['post']) == 30 and d['post'][-1]['title'] == 't34' and d['post'][-1]['keys'] == ['k34']
    assert d['morning'] == [{'at': '2026-12-12T07:00', 'title': 'm', 'body': 'line1\nline2'}]


def test_record_survives_a_broken_file():
    import json, tempfile
    path = os.path.join(tempfile.mkdtemp(), 'push.json')
    open(path, 'w').write('{not json')
    M.record('morning', {'title': 'm', 'body': 'b'}, path, at='2026-12-12T07:00')
    assert json.load(open(path))['morning'][0]['title'] == 'm'

def test_one_very_short_night_caps_at_64():
    # 19.12.2026: 4.2 h and sleep score 62 still read 83 "high". Under 5 h is a sleep flag on its own.
    data, g = snap(sl={0: 4.2}, garmin={TODAY.isoformat(): {'sleepH': 4.2, 'sleepScore': 62}})
    r = M.ready(data, g, TODAY)
    assert r['score'] <= 64 and 'שינה קצרה מאוד' in r['why'], r


def test_five_hours_is_not_the_very_short_flag():
    data, g = snap(sl={0: 5.2}, garmin={TODAY.isoformat(): {'sleepH': 5.2}})
    r = M.ready(data, g, TODAY)
    assert r['score'] == 88 and r['why'] == ['שינה קצרה'], r



def test_hrv_far_above_normal_costs_5():
    # 19.12.2026, Jonathan: an unusually high night HRV counts too (base mean + 1 SD), a small penalty, no flag.
    data, g = snap(hrv={0: 60})
    r = M.ready(data, g, TODAY)
    assert r['score'] == 95 and r['why'] == ['HRV הלילה גבוה מהרגיל'], r


def test_hrv_a_bit_high_is_normal():
    data, g = snap(hrv={0: 51.5})
    r = M.ready(data, g, TODAY)
    assert r['score'] == 100, r

if __name__ == '__main__':
    bad = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'):
            try:
                f(); print('ok  ', k)
            except Exception as e:
                bad += 1; print('FAIL', k, type(e).__name__, e)
    sys.exit(1 if bad else 0)
