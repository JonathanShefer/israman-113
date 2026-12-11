"""Tests for morning_notify.py (run: python3 sync/test_morning.py)."""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import morning_notify as M

TODAY = dt.date(2026, 12, 11)


def snap(days=70, hrv=None, rhr=None, sl=None, garmin=None, fix=None):
    """Snapshot like site/data.json: wellness rows YYYY-MM-DD|ctl|atl|hrv|rhr|sleepH|score|weight|vo2."""
    rows = []
    for i in range(days, -1, -1):
        d = TODAY - dt.timedelta(days=i)
        h = (hrv or {}).get(i, 48 if i % 2 else 52)
        r = (rhr or {}).get(i, 54)
        s = (sl or {}).get(i, 7.5)
        rows.append('%s|60|60|%s|%s|%s|85||' % (d.isoformat(), h, r, s))
    data = {'docs': {'data/well': {'rows': [';'.join(rows)]}, 'fix/main': {'sleep': fix or {}}}, 'cols': {'inc': []}}
    g = {'d': garmin if garmin is not None else {TODAY.isoformat(): {'sleepH': 7.5, 'today': True}}}
    return data, g


def test_clean_day_allows_quality():
    r = M.ready(*snap(), TODAY)
    assert r['score'] == 100 and r['todo'] == 'אפשר איכות כמתוכנן', r


def test_hrv_low_and_rhr_high_caps_at_45():
    data, g = snap(hrv={i: 35 for i in range(7)}, rhr={0: 62, 1: 62})
    r = M.ready(data, g, TODAY)
    assert r['score'] <= 45 and r['todo'] == 'יום-יומיים קלים', r


def test_rhr_high_one_day_is_not_a_flag():
    r = M.ready(*snap(rhr={0: 62}), TODAY)
    assert r['score'] > 74 and 'דופק מנוחה ▲' in r['why'], r


def test_two_short_nights_cap_at_64():
    data, g = snap(sl={0: 5.5, 1: 5.4}, garmin={TODAY.isoformat(): {'sleepH': 5.5}})
    r = M.ready(data, g, TODAY)
    assert r['score'] <= 64 and r['todo'] == 'כמתוכנן, בלי להוסיף עצימות', r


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

if __name__ == '__main__':
    bad = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'):
            try:
                f(); print('ok  ', k)
            except Exception as e:
                bad += 1; print('FAIL', k, type(e).__name__, e)
    sys.exit(1 if bad else 0)
