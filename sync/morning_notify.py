"""Morning readiness push to the phone (ntfy), sent once a day by the GitHub sync.

Wake-up signal: the first sync of the day that finds last night's sleep in site/garmin.json
(the watch closes the sleep when Jonathan gets up, and the phone uploads it to Garmin).
The score follows the app's readyScore() rules exactly (app/index.html); keep the two in step.
Env (secrets): NTFY_TOPIC for ntfy; WEBPUSH_SUB + VAPID_PRIVATE for the site's own push (iPhone home-screen app). None set: does nothing. State: site/notify.json {"last": "YYYY-MM-DD"}.
"""
import datetime as dt, json, math, os, sys, urllib.request

SITE = 'https://jonathanshefer.github.io/israman-113/'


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
        rows.append(r)
    for i, r in enumerate(rows):
        sl = lambda k, a, b: [x[k] for x in rows[max(0, i - a):i + b]]
        r['h7'] = avg(sl('hrv', 6, 1)); b = sl('hrv', 60, 0); r['bm'] = avg(b); r['bs'] = sd(b)
        r['r7'] = avg(sl('rhr', 6, 1)); r['rb'] = avg(sl('rhr', 60, 0))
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
    elif sl is not None and sl < 6: pen(12, 'שינה קצרה')
    elif sl is not None and sl < 7: pen(5, 'שינה מתחת ל-7')
    if g.get('sleepScore') is not None and g['sleepScore'] < 70: pen(5, 'ציון שינה נמוך')
    if g.get('bbHi') is not None:
        if g['bbHi'] < 40: pen(12, 'Body Battery נמוך')
        elif g['bbHi'] < 60: pen(4, 'Body Battery בינוני')
    if r['tsb'] is not None:
        if r['tsb'] < -30: fl['L'] = 1; pen(15, 'עייפות (TSB)')
        elif r['tsb'] < -22: pen(5, 'TSB נמוך')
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
    todo = 'יום-יומיים קלים' if two else 'אפשר איכות כמתוכנן' if s >= 75 else 'כמתוכנן, בלי להוסיף עצימות' if s >= 55 else 'יום קל או מנוחה פעילה'
    return {'score': s, 'lbl': lbl, 'todo': todo, 'why': why, 'miss': miss, 'sleep': sl, 'hrv': hv, 'rhr': nz(g.get('rhr'), r['rhr'])}


def hm(h):
    m = int(round(h * 60))
    return '%d:%02d' % (m // 60, m % 60)


def message(data, garmin, today, last):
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
    body = r['todo'] + '\n' + (' · '.join(r['why'][:3]) or 'הכל בטווח') + '\n' + nums
    if r['miss']:
        body += '\nחסר: ' + ', '.join(r['miss'])
    return {'title': 'מוכנות %d · %s' % (r['score'], r['lbl']), 'body': body, 'score': r['score']}


def push_payload(m):
    return json.dumps({'title': m['title'], 'body': m['body'], 'url': SITE}, ensure_ascii=False)


def vapid_key(raw):
    """VAPID private key from its base64url 32-byte value (py_vapid's from_raw reads it wrong)."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    n = int.from_bytes(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)), 'big')
    return ec.derive_private_key(n, ec.SECP256R1())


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
                                 'priority': 4 if m.get('score', 100) < 55 else 3, 'click': SITE}).encode()), timeout=20).read()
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
    m = message(data, garmin, today, last)
    if not m:
        print('notify: nothing to send'); return
    if deliver(m, S):
        json.dump({'last': today.isoformat()}, open(st_path, 'w'))
        print('notify: sent', m['title'])


if __name__ == '__main__':
    main()
