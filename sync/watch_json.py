"""site/watch.json: the small file the Garmin watch face (watch/) reads in the background.

Same numbers as the morning push (morning_notify.ready), so the watch, the app and the push never disagree.
Kept under ~1 KB: the watch gets it over Bluetooth through the phone.
Runs in the site's GitHub Action after morning_notify.py. Readiness only, never a workout suggestion (Tal sets the sessions).
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import morning_notify as mn  # noqa: E402


def r1(x):
    return None if x is None else round(x, 1)


def build(data, garmin, today):
    DM, G = mn.days(data, garmin)
    d = today.isoformat()
    rows = [DM[k] for k in sorted(DM) if k <= d and DM[k]['ctl'] is not None and DM[k]['atl'] is not None][-42:]
    rd = mn.ready(data, garmin, today) or {}
    if len(rd.get('miss') or []) >= 3:   # 22.12: today's row has load only (no HRV, resting HR or sleep yet): '-' on the watch, like the app and the widget, never 100
        rd = {}
    last = DM.get(d) or DM.get(mn.add(d, -1)) or {}
    bm, bs = last.get('bm'), last.get('bs')
    done = ''.join(sorted({a['sp'] for a in mn.acts(data) if a['date'] == d}))
    plan = ''.join(p['sp'] for p in mn.plan(data, today))
    return {
        'day': d,
        'rdy': rd.get('score'),
        'hrv': None if rd.get('hrv') is None else round(rd['hrv']),
        'hrvLo': None if bm is None or not bs else round(bm - .5 * bs),
        'hrvHi': None if bm is None or not bs else round(bm + bs),
        'ctl': [r1(r['ctl']) for r in rows],
        'atl': [r1(r['atl']) for r in rows],
        'done': done,
        'plan': plan,
        'at': int(dt.datetime.now(dt.timezone.utc).timestamp()),
    }


def main(path='site/watch.json'):
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo('Asia/Jerusalem')).date()
    except Exception:
        today = (dt.datetime.utcnow() + dt.timedelta(hours=2)).date()
    data, garmin = json.load(open('site/data.json')), json.load(open('site/garmin.json'))
    w = build(data, garmin, today)
    tmp = path + '.tmp'
    json.dump(w, open(tmp, 'w'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)
    print('watch.json:', w['rdy'], len(w['ctl']), 'days', os.path.getsize(path), 'bytes')


if __name__ == '__main__':
    main()
