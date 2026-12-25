"""Morning readiness push to the phone (ntfy), sent once a day by the GitHub sync.

Wake-up signal: the first sync of the day that finds last night's sleep in site/garmin.json
(the watch closes the sleep when Jonathan gets up, and the phone uploads it to Garmin).
The score follows the app's readyScore() rules exactly (app/index.html); keep the two in step.
Env (secrets): NTFY_TOPIC for ntfy; WEBPUSH_SUB + VAPID_PRIVATE for the site's own push (iPhone home-screen app). None set: does nothing. State: site/notify.json {"last": "YYYY-MM-DD"}.
"""
import datetime as dt, json, math, os, sys, urllib.request

SITE = 'https://jonathanshefer.github.io/israman-113/'
COACH = 'https://jonathanshefer.github.io/israman-113/'  # tapping opens the home-screen app (an iPhone web app cannot open claude.ai from a push)


def full(x):
    return x[:10] if x[:4].isdigit() and x[4:5] == '-' else '2026-' + x[:5]


def with_yr(row, d):
    if not d or not d[:4].isdigit():
        return row
    y, im = int(d[:4]), int(d[5:7])
    return ';'.join(e if not e or e[:4].isdigit() else '%d-%s' % (y - 1 if int(e[:2]) > im else y, e) for e in row.split(';'))


def avg(a):
    a = [v for v in a if v is not None]
    return sum(a) / len(a) if a else None


def sd(a):
    a = [v for v in a if v is not None]
    if len(a) < 2:
        return None
    m = sum(a) / len(a)
    return math.sqrt(sum((v - m) ** 2 for v in a) / (len(a) - 1))


def add(d, n):
    return (dt.date.fromisoformat(d) + dt.timedelta(days=n)).isoformat()


def days(data, garmin):
    """Wellness rows per day, merged the way the app's load() and parse() do."""
    docs, cols = data.get('docs') or {}, data.get('cols') or {}
    fix = {k: v for k, v in ((docs.get('fix/main') or {}).get('sleep') or {}).items()}
    well = list((docs.get('data/well') or {}).get('rows') or [])
    incs = sorted((c.get('data') or {} for c in cols.get('inc') or []), key=lambda x: x.get('date') or '')
    for x in incs:
        well += [with_yr(r, x.get('date')) for r in x.get('well') or []]
    m = {}
    for s in ';'.join(well).split(';'):
        if s:
            m[full(s.split('|')[0])] = s
    G = dict((garmin or {}).get('d') or {})
    for c in cols.get('garmin') or []:
        G.update((c.get('data') or {}).get('d') or {})
    for d, h in fix.items():
        g = dict(G.get(d) or {}); g['sleepH'] = float(h); G[d] = g
    rows = []
    for d in sorted(m):
        f = m[d].split('|') + [''] * 9
        if d in fix:
            f[5] = str(fix[d])
        n = lambda i: None if f[i] in ('', None) else float(f[i])
        r = {'date': d, 'ctl': n(1), 'atl': n(2), 'hrv': n(3), 'rhr': n(4), 'sl': n(5)}
        g = G.get(d)
        if g:
            if r['hrv'] is None and g.get('hrv') is not None: r['hrv'] = g['hrv']
            if r['rhr'] is None and g.get('rhr') is not None and not g.get('today'): r['rhr'] = g['rhr']
            if r['sl'] is None and g.get('sleepH') is not None: r['sl'] = g['sleepH']
            if (g.get('man') or {}).get('rhr') is not None: r['rhr'] = g['man']['rhr']  # typed by hand, wins over sync (same as app parse())
        rows.append(r)
    for i, r in enumerate(rows):
        sl = lambda k, a, b: [x[k] for x in rows[max(0, i - a):i + b]]
        base = lambda k: [x[k] for x in rows[max(0, i - 67):max(0, i - 7)]]  # 60 days before this week (same as app parse())
        r['h7'] = avg(sl('hrv', 6, 1)); b = base('hrv'); r['bm'] = avg(b); r['bs'] = sd(b)
        r['r7'] = avg(sl('rhr', 6, 1)); r['rb'] = avg(base('rhr'))
        r['tsb'] = r['ctl'] - r['atl'] if r['ctl'] is not None and r['atl'] is not None else None
        r['acwr'] = r['atl'] / r['ctl'] if r['ctl'] and r['atl'] is not None else None
    return {r['date']: r for r in rows}, G


def nz(a, b):
    return a if a is not None else b


def ready(data, garmin, today):
    DM, G = days(data, garmin)
    d = today.isoformat()
    r = DM.get(d) or DM.get(add(d, -1))
    if not r:
        return None
    g, y = G.get(d) or {}, DM.get(add(r['date'], -1)) or {}
    s, why, miss = 100, [], []
    fl = {'H': 0, 'R': 0, 'S': 0, 'L': 0}

    def pen(v, t):
        nonlocal s
        s -= v; why.append(t)
    hv = nz(g.get('hrv'), r['hrv'])
    lo = r['bm'] - .5 * r['bs'] if r['bm'] is not None and r['bs'] else None
    if hv is None: miss.append('HRV')
    if r['h7'] is not None and lo is not None and r['h7'] < lo:
        fl['H'] = 1; pen(12, 'HRV שבועי ▼')
    elif hv is not None and lo is not None:
        if hv < r['bm'] - r['bs']: pen(10, 'HRV הלילה ▼')
        elif hv < lo: pen(5, 'HRV הלילה ▼')
        elif hv > r['bm'] + r['bs']: pen(5, 'HRV הלילה גבוה מהרגיל')  # unusually high counts too (19.12.2026)
    hi = lambda v: v is not None and r['rb'] is not None and v >= r['rb'] + 5
    if r['rhr'] is None: miss.append('דופק')
    if hi(r['rhr']) and hi(y.get('rhr')):
        fl['R'] = 1; pen(15, 'דופק מנוחה ▲ יומיים')
    elif hi(r['rhr']): pen(6, 'דופק מנוחה ▲')
    elif r['rhr'] is not None and r['rb'] is not None and r['rhr'] >= r['rb'] + 3: pen(3, 'דופק מנוחה ▲')
    sl = nz(g.get('sleepH'), r['sl'])
    n3 = 0
    for i in range(3):
        x = add(r['date'], -i)
        v = nz((G.get(x) or {}).get('sleepH'), (DM.get(x) or {}).get('sl')) if i else sl
        n3 += v is not None and v < 6
    if sl is None: miss.append('שינה')
    if n3 >= 2:
        fl['S'] = 1; pen(22, 'שינה קצרה %d לילות' % n3)
    elif sl is not None and sl < 5:
        fl['S'] = 1; pen(18, 'שינה קצרה מאוד')  # one night under 5 h is a flag on its own (19.12.2026)
    elif sl is not None and sl < 6: pen(12, 'שינה קצרה')
    elif sl is not None and sl < 7: pen(5, 'שינה מתחת ל-7')
    if g.get('sleepScore') is not None and g['sleepScore'] < 70: pen(5, 'ציון שינה נמוך')
    if g.get('bbHi') is not None:
        if g['bbHi'] < 40: pen(12, 'Body Battery נמוך')
        elif g['bbHi'] < 60: pen(4, 'Body Battery בינוני')
    if r['tsb'] is not None:
        if r['tsb'] < -30: fl['L'] = 1; pen(15, 'עייפות (TSB)')  # -10..-30 is the planned build range: no penalty
    if r['acwr'] is not None:
        if r['acwr'] > 1.5: fl['L'] = 1; pen(10, 'ACWR גבוה')
        elif r['acwr'] > 1.3: pen(4, 'ACWR גבוה')
    p = DM.get(add(r['date'], -3))
    if p and r['tsb'] is not None and p['tsb'] is not None and r['tsb'] - p['tsb'] >= 5 and (
            (r['h7'] is not None and p['h7'] is not None and r['bs'] and p['h7'] - r['h7'] >= .5 * r['bs']) or
            (r['r7'] is not None and p['r7'] is not None and r['r7'] - p['r7'] >= 2)):
        pen(4, 'צורה ▲ אבל הגוף ▼')
    s = max(0, min(100, math.floor(s + .5)))
    two, nf = fl['H'] and fl['R'], sum(fl.values())
    if two: s = min(s, 45)
    elif nf >= 2: s = min(s, 54)
    elif fl['S']: s = min(s, 64)
    elif nf: s = min(s, 74)
    lbl = 'גבוהה' if s >= 75 else 'בינונית' if s >= 55 else 'נמוכה'
    todo = 'מוכנות נמוכה: שני דגלים יחד' if two else 'מוכן לאימון איכות' if s >= 75 else 'מוכן לאימון רגיל, פחות לעצימות' if s >= 55 else 'לא מוכן לאימון קשה'
    return {'score': s, 'lbl': lbl, 'todo': todo, 'why': why, 'miss': miss, 'sleep': sl, 'hrv': hv, 'rhr': nz(g.get('rhr'), r['rhr'])}


def hm(h):
    m = int(round(h * 60))
    return '%d:%02d' % (m // 60, m % 60)


def message(data, garmin, today, last, temp_at=None):
    """The push for today, or None (already sent today, or last night's sleep is not in yet)."""
    d = today.isoformat()
    if last == d or ((garmin or {}).get('d') or {}).get(d, {}).get('sleepH') is None:
        return None
    r = ready(data, garmin, today)
    if not r:
        return None
    nums = ' · '.join(x for x in (
        'שינה ' + hm(r['sleep']) if r['sleep'] is not None else '',
        'HRV %d' % round(r['hrv']) if r['hrv'] is not None else '',
        'דופק %d' % round(r['rhr']) if r['rhr'] is not None else '') if x)
    DM, _ = days(data, garmin)
    p = plan(data, today)
    lines = [r['todo'] + (' · ' + ' · '.join(r['why'][:3]) if r['why'] else ''),
             weather_line(p, temp_at), nums,
             load_line(DM, today.isoformat()), reminder_line(p)]
    if r['miss']:
        lines.append('חסר: ' + ', '.join(r['miss']))
    left = (RACE - today).days
    title = 'מוכנות %d · %s' % (r['score'], r['lbl']) + (' · עוד %d ימים' % left if left > 0 else '')
    return {'title': title, 'body': '\n'.join(x for x in lines if x), 'score': r['score']}


RACE = dt.date(2027, 1, 29)
SPORT = {'R': 'ריצה', 'B': 'אופניים', 'S': 'שחייה'}
CAT = {'easy': 'קלה', 'long': 'ארוכה', 'long_fast': 'ארוכה מהירה', 'recovery': 'התאוששות', 'tempo': 'טמפו',
       'intervals': 'אינטרוולים', 'race': 'מבחן', 'grey': 'מתונה-קשה', 'brick': 'Brick', 'endur': 'סיבולת',
       'long_ride': 'ארוכה', 'long_int': 'ארוכה בעצימות', 'ss': 'Sweet spot', 'thr': 'סף', 'vo2': 'VO2',
       'ftp': 'מבחן FTP', 'sim': 'סימולציית נטפים', 'swim_easy': 'קלה', 'swim_int': 'עצימות', 'swim_long': 'ארוכה'}
HARD = {'intervals', 'tempo', 'long_fast', 'race', 'long_int', 'ss', 'thr', 'vo2', 'ftp', 'sim', 'swim_int', 'grey'}


def acts(data):
    """Session rows (data/acts + inc), one per date+hour+sport, later wins."""
    docs, cols = data.get('docs') or {}, data.get('cols') or {}
    rows = list((docs.get('data/acts') or {}).get('rows') or [])
    for x in sorted((c.get('data') or {} for c in cols.get('inc') or []), key=lambda x: x.get('date') or ''):
        rows += [with_yr(r, x.get('date')) for r in x.get('acts') or []]
    m = {}
    for r in rows:
        f = r.split('|')
        if len(f) < 6 or f[1] not in SPORT:
            continue
        d, h = full(f[0]), (f[0].split(' ') + [''])[1]
        try:
            mins = float(f[5])
        except ValueError:
            continue
        m[d + ' ' + h + '|' + f[1]] = {'date': d, 'hour': int(h[:2]) if h[:2].isdigit() else None, 'sp': f[1], 'v': f[2] == '1', 'cat': f[3], 'min': mins}
    return list(m.values())


def plan(data, day):
    """Used only for the weather hour and reminders, never shown as a suggestion (Tal sets the sessions).
    The fixed week: what Jonathan did on this weekday in the last 8 weeks (a sport seen in 3+ of them)."""
    past = [(day - dt.timedelta(days=7 * k)).isoformat() for k in range(1, 9)]
    by = {}
    for a in acts(data):
        if a['date'] in past:
            by.setdefault(a['sp'], []).append(a)
    out = []
    for sp, L in by.items():
        if len({a['date'] for a in L}) < 3:
            continue
        mode = lambda xs: max(set(xs), key=xs.count)
        mins = sorted(a['min'] for a in L)
        # time of day from the last 3 weeks only (the schedule shifts); ties go to the latest
        hours = [a['hour'] for a in sorted(L, key=lambda a: a['date'], reverse=True) if a['hour'] is not None][:3]
        mode_h = lambda xs: max(xs, key=lambda h: (xs.count(h), -xs.index(h)))
        out.append({'sp': sp, 'cat': mode([a['cat'] for a in L]), 'min': int(round(mins[len(mins) // 2] / 5) * 5),
                    'hour': mode_h(hours) if hours else None, 'v': sum(a['v'] for a in L) * 2 > len(L)})
    return sorted(out, key=lambda x: (x['hour'] is None, x['hour'] or 0))


def load_line(DM, d):
    r = DM.get(d) or DM.get(add(d, -1))
    if not r:
        return ''
    w = []
    if r['tsb'] is not None and r['tsb'] < -30:
        w.append('צורה %d: עייף מדי' % round(r['tsb']))
    if r['acwr'] is not None and r['acwr'] > 1.3:
        w.append('ACWR %.2f: %s' % (r['acwr'], 'סיכון' if r['acwr'] > 1.5 else 'זהירות'))
    p = DM.get(add(r['date'], -7))
    if p and r['ctl'] is not None and p['ctl'] is not None and r['ctl'] - p['ctl'] > 8:
        w.append('ramp +%.1f בשבוע: גבוה' % (r['ctl'] - p['ctl']))
    return '⚠️ ' + ' · '.join(w) if w else ''


def weather_line(p, temp_at):
    """Feels-like temperature at the usual hour of the first outdoor run or ride."""
    o = next((x for x in p if not x['v'] and x['sp'] in 'RB' and x['hour'] is not None), None)
    if not o or not temp_at:
        return ''
    try:
        t = temp_at(o['hour'])
    except Exception:
        return ''
    if t is None:
        return ''
    line = '🌡️ %d° מורגש ב-%02d:00' % (round(t), o['hour'])
    return line + (' · חם: לפי דופק, להרבות שתייה' if t >= 27 else '')


def reminder_line(p):
    r = []
    if any(x['min'] > 90 for x in p):
        r.append('🍌 אימון ארוך: 60-90 ג׳ פחמימות לשעה')
    if any(x['sp'] == 'R' for x in p):
        r.append('🦵 איך האכילס הבוקר?')
    return ' · '.join(r)


def open_meteo(day):
    """feels-like temperature by hour, Tel Aviv."""
    u = ('https://api.open-meteo.com/v1/forecast?latitude=32.08&longitude=34.78&hourly=apparent_temperature'
         '&timezone=Asia%2FJerusalem&start_date={0}&end_date={0}').format(day.isoformat())
    h = json.load(urllib.request.urlopen(u, timeout=15))['hourly']
    T = dict(zip(h['time'], h['apparent_temperature']))
    return lambda hour: T.get('%sT%02d:00' % (day.isoformat(), hour))


def push_payload(m):
    return json.dumps({'title': m['title'], 'body': m['body'], 'url': COACH}, ensure_ascii=False)


def vapid_key(raw):
    """VAPID private key from its base64url 32-byte value (py_vapid's from_raw reads it wrong)."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    n = int.from_bytes(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)), 'big')
    return ec.derive_private_key(n, ec.SECP256R1())


def record(kind, m, path='site/push.json', at=None, keep=30):
    """Save a sent push (title, body, and for a workout its session keys) so the site and app can show it in words."""
    try:
        d = json.load(open(path))
        assert isinstance(d, dict)
    except Exception:
        d = {}
    if at is None:
        try:
            from zoneinfo import ZoneInfo
            at = dt.datetime.now(ZoneInfo('Asia/Jerusalem')).strftime('%Y-%m-%dT%H:%M')
        except Exception:
            at = (dt.datetime.utcnow() + dt.timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')
    e = {'at': at, 'title': m['title'], 'body': m['body']}
    if m.get('keys'):
        e['keys'] = list(m['keys'])
    d[kind] = (d.get(kind) or [])[-(keep - 1):] + [e]
    tmp = path + '.tmp'
    json.dump(d, open(tmp, 'w'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, path)


def deliver(m, senders):
    """True when at least one channel took the message."""
    ok = False
    for f in senders:
        try:
            f(m); ok = True
        except Exception as e:
            print('notify: %s failed %s' % (getattr(f, '__name__', 'sender'), type(e).__name__))
    return ok


def senders():
    out = []
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    if topic:
        def ntfy(m):
            urllib.request.urlopen(urllib.request.Request(
                'https://ntfy.sh/', method='POST', headers={'Content-Type': 'application/json'},
                data=json.dumps({'topic': topic, 'title': m['title'], 'message': m['body'],
                                 'priority': 4 if m.get('score', 100) < 55 else 3, 'click': COACH}).encode()), timeout=20).read()
        out.append(ntfy)
    sub, key = os.environ.get('WEBPUSH_SUB', '').strip(), os.environ.get('VAPID_PRIVATE', '').strip()
    if sub and key:
        def webpush(m):
            from pywebpush import webpush as wp
            from py_vapid import Vapid02
            v = Vapid02(private_key=vapid_key(key))
            wp(subscription_info=json.loads(sub), data=push_payload(m), vapid_private_key=v,
               vapid_claims={'sub': 'mailto:israman-113@users.noreply.github.com'}, ttl=12 * 3600, headers={'Urgency': 'high'})
        out.append(webpush)
    return out


def main():
    S = senders()
    if not S:
        print('notify: no channel configured, skipped'); return
    try:
        from zoneinfo import ZoneInfo
        today = dt.datetime.now(ZoneInfo('Asia/Jerusalem')).date()
    except Exception:
        today = (dt.datetime.utcnow() + dt.timedelta(hours=2)).date()
    st_path = 'site/notify.json'
    try:
        last = json.load(open(st_path)).get('last')
    except Exception:
        last = None
    data, garmin = json.load(open('site/data.json')), json.load(open('site/garmin.json'))
    try:
        wx = open_meteo(today)
    except Exception:
        wx = None
    m = message(data, garmin, today, last, wx)
    if not m:
        print('notify: nothing to send'); return
    if deliver(m, S):
        try:
            st = json.load(open(st_path))  # keep other keys (post_notify's 'post' list)
        except Exception:
            st = {}
        st['last'] = today.isoformat()
        json.dump(st, open(st_path, 'w'), ensure_ascii=False)
        try:
            record('morning', m)
        except Exception as e:
            print('notify: record failed', type(e).__name__)
        print('notify: sent', m['title'])


if __name__ == '__main__':
    main()
