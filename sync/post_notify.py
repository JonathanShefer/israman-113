"""Post-workout push, one per new session (spec: docs/notify/post-workout-spec.md). No LLM: every line is computed.

Runs in GitHub Actions next to morning_notify.py (every 30 min):  python3 sync/post_notify.py
  --dry KEY      print the push for one session ("YYYY-MM-DD HH|R" or "MM-DD HH|R"), send nothing, write nothing
  --dry-last N   the same for the last N sessions
Env: SITE_DIR (default "site"), WEBPUSH_SUB + VAPID_PRIVATE and/or NTFY_TOPIC (channels; none = skipped),
     INTERVALS_API_KEY + INTERVALS_ATHLETE_ID (optional: run threshold pace and swim CSS from sport settings).
State: SITE_DIR/notify.json, key "post" = session keys already pushed (last 60). Other keys are kept.
"""
import datetime as dt, json, math, os, re, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import morning_notify as M

SITE = M.SITE
SPN = {'R': 'ריצה', 'B': 'אופניים', 'S': 'שחייה', 'W': 'כוח'}
GROUP = {'long_int': 'bint', 'sim': 'bint', 'endur': 'bend', 'long_ride': 'bend', 'easy': 'reasy', 'recovery': 'reasy',
         'tempo': 'rmid', 'grey': 'rmid', 'long_fast': 'rmid'}
EASY = {'easy', 'recovery', 'endur'}            # z12 < 60 = too hard (swim_easy left out: wrist HR is not used in swims)
FAST = {'tempo', 'intervals', 'race', 'long_fast', 'grey'}
REPS_IF = {'ss': (.84, .94), 'thr': (.95, 1.05), 'vo2': (1.06, 1.20)}
PB = [(7.5, 260, '5 ק"מ'), (16, 271, '10 ק"מ'), (99, 277, 'חצי')]   # race PBs, sec/km
BRICK_PACE = 313                                                    # race run 1:50 = 5:13/km
DAYN = ['בשני', 'בשלישי', 'ברביעי', 'בחמישי', 'בשישי', 'בשבת', 'בראשון']
PAIN = re.compile('אכילס|כאב|pain|achilles', re.I)
T_MAX, B_MAX, L12_MAX = 32, 250, 120


# ---------- formatting ----------
def rnd(x):
    return int(math.floor(x + .5))


def hm(mins):
    m = rnd(mins)
    return '%d:%02d' % (m // 60, m % 60)


def ms(sec):
    s = rnd(sec)
    return '%d:%02d' % (s // 60, s % 60)


def dm(d):
    return '%d.%d' % (int(d[8:10]), int(d[5:7]))


def pct(x):
    return '%+.1f%%' % x


def kc(n):
    return '{:,}'.format(rnd(n))


def fnum(x):
    try:
        return float(x) if x not in ('', None) else None
    except ValueError:
        return None


def med(a):
    a = sorted(a)
    return (a[len(a) // 2] + a[(len(a) - 1) // 2]) / 2.0 if a else None


# ---------- sessions ----------
def sessions(data):
    """All session rows, one per "YYYY-MM-DD HH|sport", later row wins (like the app's parse() and morning_notify.acts())."""
    docs, cols = data.get('docs') or {}, data.get('cols') or {}
    raw = list((docs.get('data/acts') or {}).get('rows') or [])
    for x in sorted((c.get('data') or {} for c in cols.get('inc') or []), key=lambda x: x.get('date') or ''):
        raw += [M.with_yr(r, x.get('date')) for r in x.get('acts') or []]
    m = {}
    for r in raw:
        f = r.split('|')
        if len(f) < 6 or f[1] not in ('R', 'B', 'S', 'W'):
            continue
        hh = (f[0].split(' ') + [''])[1]
        mins = fnum(f[5])
        hh, _, mm = hh.partition(':')   # "09", or "09:38" for a second session of the sport in that hour
        if not hh.isdigit() or mins is None:
            continue
        f += [''] * 18
        d = M.full(f[0])
        h = '%02d' % int(hh) + (':' + mm if mm else '')
        s = dict(key='%s %s|%s' % (d, h, f[1]), ord='%s %s %s' % (d, h, f[1]), date=d, hh='%02d' % int(hh), sp=f[1], v=f[2] == '1', cat=f[3], name=f[4],
                 min=mins, km=fnum(f[6]), elev=fnum(f[7]), load=fnum(f[8]), hr=fnum(f[9]), pace=fnum(f[10]), np=fnum(f[11]),
                 IF=fnum(f[12]), ef=fnum(f[13]), dc=fnum(f[14]), tp=fnum(f[15]), z12=fnum(f[16]), eftp=fnum(f[17]))
        s['start'] = dt.datetime.fromisoformat(d) + dt.timedelta(hours=int(hh), minutes=int(mm or 30))   # usually only the hour is known
        s['end'] = s['start'] + dt.timedelta(minutes=mins)
        m[s['key']] = s
    return sorted(m.values(), key=lambda s: s['ord'])


def env(s):
    if s['sp'] == 'S':
        return 'pool' if 'pool' in s['name'].lower() or s['v'] else 'ow'
    return 'home' if s['v'] else 'out'


def grp(s):
    return GROUP.get(s['cat'], s['cat'])


def hr_bad(s):
    return s['sp'] in 'RB' and s['hr'] is not None and s['hr'] < 100 and (s['IF'] or 0) > .6


def ef(s):
    if hr_bad(s) or not s['hr']:
        return None
    if s['sp'] == 'B':
        return s['ef'] if s['ef'] is not None else (s['np'] / s['hr'] if s['np'] else None)
    if s['sp'] == 'R' and s['pace']:
        return 60000.0 / s['pace'] / s['hr']
    return None


def heat_ok(ta, tb):
    """EF, pace/HR and decoupling are compared only within 6°C, or both under 15°C, never across 25°C."""
    if ta is None or tb is None:
        return True
    if (ta > 25) != (tb > 25):
        return False
    return abs(ta - tb) <= 6 or (ta < 15 and tb < 15)


def units(rows):
    """Back-to-back rides are one session; a run right after a ride (or cat brick) is a Brick with it."""
    out = []
    for s in rows:
        if s['sp'] == 'W':
            out.append([s]); continue
        p = out[-1][-1] if out else None
        if p and p['sp'] == 'B' and s['sp'] in 'BR' and p['date'] == s['date'] and (
                s['start'] <= p['end'] + dt.timedelta(minutes=50) or
                (s['cat'] == 'brick' and s['start'] - p['end'] <= dt.timedelta(hours=3))):
            out[-1].append(s)
        elif p and p['sp'] == s['sp'] == 'R' and out[-1][0]['sp'] == 'B' and p['date'] == s['date'] and s['start'] <= p['end'] + dt.timedelta(minutes=50):
            out[-1].append(s)   # the brick's run in two files
        else:
            out.append([s])
    U = []
    for L in out:
        brick = any(x['sp'] == 'R' for x in L) and any(x['sp'] == 'B' for x in L)
        main = next(x for x in L if x['sp'] == 'R') if brick else L[0]
        U.append({'members': L, 'brick': brick, 'main': main, 'key': main['key'], 'end': L[-1]['end']})
    return U


def merged(L):
    """One ride from consecutive segments (ROUVY routes)."""
    if len(L) == 1:
        return L[0]
    t = sum(x['min'] for x in L)
    w = lambda k: (sum(x[k] * x['min'] for x in L if x[k] is not None) / sum(x['min'] for x in L if x[k] is not None)
                   if any(x[k] is not None for x in L) else None)
    sm = lambda k: sum(x[k] for x in L if x[k] is not None) if any(x[k] is not None for x in L) else None
    s = dict(L[0])
    s.update(min=t, km=sm('km'), elev=sm('elev'), load=sm('load'), hr=w('hr'), IF=w('IF'), ef=w('ef'), z12=w('z12'), dc=None,
             np=max([x['np'] for x in L if x['np']] or [None]) if any(x['np'] for x in L) else None,
             cat=max(L, key=lambda x: x['min'])['cat'], eftp=L[-1]['eftp'], end=L[-1]['end'])
    if any(hr_bad(x) for x in L):
        s['hr'], s['IF'] = min(x['hr'] or 999 for x in L), max(x['IF'] or 0 for x in L)
    return s


# ---------- laps and streams ----------
def read_laps(docs):
    L, k = {}, None
    for d in sorted(docs, key=lambda d: (d.get('id') == 'live', d.get('id') or '')):
        for r in (d.get('data') or d).get('rows') or []:
            if r[:1] == '+':
                if k in L:
                    L[k] += r[1:]
            else:
                i = r.find('#')
                if i > 0:
                    k = r[:i]; L[k] = r[i + 1:]
    return L


def laps_of(s, LAPS):
    out = []
    for x in (LAPS.get(s['key'][5:]) or LAPS.get(s['key']) or '').split(';'):
        if not x:
            continue
        f = [fnum(v) for v in x[1:].split(',')] + [None] * 7
        if (f[0] or 0) >= 10:
            out.append({'w': x[0] == 'W', 'sec': f[0], 'm': f[1] or 0, 'hr': f[3], 'W': f[6]})
    return out


def reps(s, LAPS):
    """Work reps: consecutive W laps with no R between are one rep; a slow leading W lap over 5' is the warm-up."""
    L = laps_of(s, LAPS)
    spd = lambda l: l['W'] if s['sp'] == 'B' else (l['m'] / l['sec'] if l['m'] else None)
    while L and L[0]['w'] and (s['sp'] == 'R' or L[0]['sec'] > 300):
        rest = [spd(l) for l in L[1:] if l['w'] and spd(l)]
        if rest and spd(L[0]) is not None and spd(L[0]) < .85 * med(rest):
            L = L[1:]
        else:
            break
    # 22.12: the easy run home after the last rest is marked work too (21.12: a 9th "rep" at 6:51)
    while s['sp'] == 'R' and len(L) > 2 and L[-1]['w']:
        rest = [spd(l) for l in L[:-1] if l['w'] and spd(l)]
        if len(rest) > 1 and (spd(L[-1]) is None or spd(L[-1]) < .85 * med(rest)):
            L = L[:-1]
        else:
            break
    out, cur = [], None
    for l in L + [{'w': False}]:
        if l['w']:
            if not cur or s['sp'] == 'S':   # swim: every W lap is its own rep
                cur = {'sec': 0, 'm': 0, 'hrs': 0, 'hrt': 0, 'Ws': 0, 'Wt': 0}; out.append(cur)
            cur['sec'] += l['sec']; cur['m'] += l['m']
            if l['hr']: cur['hrs'] += l['hr'] * l['sec']; cur['hrt'] += l['sec']
            if l['W']: cur['Ws'] += l['W'] * l['sec']; cur['Wt'] += l['sec']
        else:
            cur = None
    for r in out:
        r['hr'] = r['hrs'] / r['hrt'] if r['hrt'] else None
        r['W'] = r['Ws'] / r['Wt'] if r['Wt'] else None
        r['pace'] = r['sec'] / r['m'] * (100 if s['sp'] == 'S' else 1000) if r['m'] else None
    return out


def stream_dc(s, ST):
    """Run decoupling like intervals_sync.py: m/min per beat, first half vs second half of the 10 s bins."""
    x = ST.get(s['key'][5:]) or ST.get(s['key'])
    if not x:
        return None
    pr = [(v * .6, h) for v, h in zip(x.get('v') or [], x.get('h') or []) if v and h]
    if len(pr) <= 20:
        return None
    m = len(pr) // 2
    r1 = sum(a for a, _ in pr[:m]) / sum(b for _, b in pr[:m])
    r2 = sum(a for a, _ in pr[m:]) / sum(b for _, b in pr[m:])
    return (r1 - r2) / r1 * 100 if r1 else None


# ---------- context ----------
class Ctx:
    def __init__(self, data, garmin, streams, kcal, now, thr=None):
        self.data, self.garmin, self.now, self.thr = data, garmin or {}, now, thr or {}
        cols = data.get('cols') or {}
        self.rows = sessions(data)
        self.units = units(self.rows)
        self.by = {s['key']: u for u in self.units for s in u['members']}
        self.laps = read_laps(cols.get('laps') or [])
        st = dict((streams or {}).get('s') or {})
        for c in cols.get('streams') or []:
            o = c.get('data') or {}
            if o.get('k'):
                st[o['k']] = o
        self.streams, self.kcal = st, kcal or {}
        self.notes = cols.get('notes') or []
        self.DM, self.G = M.days(data, garmin)
        self._ready = {}

    def unit(self, key):
        if key in self.by:
            return self.by[key]
        hit = [k for k in self.by if k[5:] == key]
        return self.by[hit[-1]] if hit else None

    def ready(self, d):
        if d not in self._ready:
            try:
                self._ready[d] = M.ready(self.data, self.garmin, dt.date.fromisoformat(d))
            except Exception:
                self._ready[d] = None
        return self._ready[d]


# ---------- evaluation ----------
def dcof(s, c):
    if hr_bad(s):
        return None
    if s['dc'] is not None:
        return s['dc']
    return stream_dc(s, c.streams) if s['sp'] == 'R' else None


def candidates(P, c, g):
    lo = M.add(P['date'], -84)
    out = [s for s in c.rows if s['sp'] == P['sp'] and lo <= s['date'] and s['ord'] < P['ord'] and s['date'] < P['date']
           and (s['cat'] == 'brick' if g == 'brick' else grp(s) == g) and env(s) == env(P)
           and (P['sp'] == 'S' or env(P) == 'home' or heat_ok(P['tp'], s['tp']))]
    return sorted(out, key=lambda s: s['key'], reverse=True)


def same_day(P, C):
    wd = dt.date.fromisoformat(P['date']).weekday()
    return [s for s in C if dt.date.fromisoformat(s['date']).weekday() == wd]


def pick(P, C):
    """Same weekday first (nearest week back), then the latest of the group on any day."""
    sd = same_day(P, C)
    return sd[0] if sd else (C[0] if C else None)


def chg(a, b):
    return (a / b - 1) * 100 if a is not None and b else None


def cmp_text(name, v, cv, ch, cs, f, vol=''):
    if ch is None:
        return '%s %s' % (name, f(v))
    if abs(ch) < 1:
        return '%s %s כמו %s%s' % (name, f(v), dm(cs['date']), vol)
    return '%s %s מול %s (%s) %s' % (name, f(v), f(cv), dm(cs['date']), pct(ch))


def best_of(P, C, metric, hi=True):
    sd = [s for s in same_day(P, C)[:8] if metric(s) is not None]
    v = metric(P)
    if v is None or len(sd) + 1 < 4:
        return ''
    vals = [metric(s) for s in sd]
    day = DAYN[dt.date.fromisoformat(P['date']).weekday()]
    if (v > max(vals)) if hi else (v < min(vals)):
        return ', הכי טוב מ-%d %s' % (len(sd) + 1, day)
    if (v < min(vals)) if hi else (v > max(vals)):
        return ', הכי חלש מ-%d %s' % (len(sd) + 1, day)
    return ''


def evaluate(u, c):
    """Everything the push needs: line 1 parts, line 2, verdict inputs and the comparison."""
    if u['brick']:
        return eval_brick(u, c)
    P = merged(u['members'])
    g, sp = grp(P), P['sp']
    ev = {'P': P, 'cmp': None, 'warn': [], 'l1': [], 'l2a': '', 'l2b': ''}
    dur, km = hm(P['min']), ('%.1f ק"מ' % P['km'] if P['km'] else '')
    dc = dcof(P, c) if len(u['members']) == 1 else None
    C = candidates(P, c, g)
    bad = hr_bad(P) or any(hr_bad(x) for x in u['members'])
    E = (lambda s: s['pace']) if sp == 'S' else ef
    hi = sp != 'S'
    cs = pick(P, [s for s in C if E(s) is not None]) if E(P) is not None or sp == 'S' else pick(P, C)
    ev['cmp'] = cs
    v, cv = E(P), (E(cs) if cs else None)
    ch = chg(v, cv)
    gain = None if ch is None else (ch if hi else -ch)
    vol_up = bool(cs and (chg(P['min'], cs['min']) or 0) >= 5)
    if cs and sp == 'B' and P['np'] and cs['np'] and chg(P['np'], cs['np']) >= 5:
        vol_up = True
    if cs and sp == 'R' and P['pace'] and cs['pace'] and -chg(P['pace'], cs['pace']) >= 5:
        vol_up = True
    dmin = rnd(P['min'] - cs['min']) if cs else 0
    vol = ", ב-%+d דק'" % dmin if cs and abs(dmin) >= .05 * cs['min'] else ''
    load = 'עומס %d' % rnd(P['load']) + (' (שיא)' if record(P, c) else '') if P['load'] is not None else ''
    hr = 'דופק %d' % rnd(P['hr']) if P['hr'] else ''
    efs = lambda x: '%.2f' % x
    ef_txt = cmp_text('EF', v, cv, ch, cs, efs, vol) if v is not None else ''
    dct = 'decoupling ' + pct(dc) if dc is not None else ''
    z = 'z12 %d%%' % rnd(P['z12']) if P['z12'] is not None and not bad else ''
    thr_fail, plan = [], ''
    strong_type = None   # a reason that replaces the generic "EF +x% / +N min" one

    if sp == 'B':
        ratio = P['np'] / P['eftp'] if P['np'] and P['eftp'] else None
        power = 'NP %dW' % rnd(P['np']) if P['np'] else ('%.1f קמ"ש' % (P['km'] / P['min'] * 60) if P['km'] else '')
        reps_ = reps(P, c.laps) if g in REPS_IF and len(u['members']) == 1 else []
        rW = [r['W'] for r in reps_ if r['W']]
        if g in REPS_IF and rW and P['eftp']:
            lo, hi_ = REPS_IF[g]
            mW = sum(rW) / len(rW)
            cv_ = (sum((x - mW) ** 2 for x in rW) / len(rW)) ** .5 / mW * 100
            fade = (rW[-1] / rW[0] - 1) * 100
            ev['l1'] = [(dur, 0), (km, 0), (power, 0), ('IF %.2f' % P['IF'] if P['IF'] else '', 0), (load, 1)]
            ev['l2a'] = 'חזרות %dW = %.2f מ-eFTP' % (rnd(mW), mW / P['eftp'])
            ev['l2b'] = 'פיזור %.1f%%' % cv_
            if not lo <= mW / P['eftp'] <= hi_:
                thr_fail.append('חזרות %.2f מ-eFTP, מחוץ ל-%.2f-%.2f' % (mW / P['eftp'], lo, hi_))
            if cv_ > 3:
                thr_fail.append('פיזור %.1f%% בחזרות, מעל 3%%' % cv_)
            if fade < -3:
                thr_fail.append('חזרה אחרונה %s מהראשונה' % pct(fade))
            plan = strong_type = 'חזרות %.2f מ-eFTP, פיזור %.1f%%' % (mW / P['eftp'], cv_)
        elif P['cat'] == 'ftp':
            prev = next((s for s in reversed(c.rows) if s['sp'] == 'B' and s['ord'] < P['ord'] and s['eftp']), None)
            ev['l1'] = [(dur, 0), (km, 0), (power, 0), (load, 1)]
            fch = chg(P['eftp'], prev['eftp']) if prev and P['eftp'] else None
            ev['l2a'] = ('eFTP %dW מול %dW %s' % (rnd(P['eftp']), rnd(prev['eftp']), pct(fch))) if fch is not None else (
                'eFTP %dW' % rnd(P['eftp']) if P['eftp'] else '')
            gain = fch
            if fch is not None and fch <= -3:
                thr_fail.append('eFTP %s' % pct(fch))
            plan = strong_type = ev['l2a'] or 'מבחן FTP'
            vol_up = False
            if fch is not None and fch >= 1:
                gain = 3
        else:
            ev['l1'] = [(dur, 0), (km, 0), ("%d מ'" % rnd(P['elev']) if g == 'bint' and P['elev'] else '', 1),
                        (power, 0), (hr, 0), (load, 1)]
            ev['l2a'] = ef_txt
            ev['l2b'] = dct if g == 'bint' else z
            if g == 'bint' and ratio:
                where = 'בטווח המרוץ' if .75 <= ratio <= .85 else 'מתחת לטווח המרוץ' if ratio < .75 else 'מעל טווח המרוץ'
                plan = strong_type = '%.2f מ-eFTP, %s' % (ratio, where) + (', בלי שחיקה' if dc is not None and dc < 5 else '')
                if ratio < .75:
                    ev['cap'] = 1
                if ratio > .85 and P['min'] > 90:
                    thr_fail.append('%.2f מ-eFTP ב-%s, מעל טווח המרוץ' % (ratio, hm(P['min'])))
            if g == 'bend':
                if P['IF'] is not None and P['IF'] > .75:
                    thr_fail.append('IF %.2f, מעל 0.75' % P['IF'])
                if P['z12'] is not None and not bad and P['z12'] < 80:
                    thr_fail.append('רק %d%% קל, מתחת ל-80%%' % rnd(P['z12']))
                plan = ', '.join(x for x in ('IF %.2f' % P['IF'] if P['IF'] else '', z) if x)
        if not P['np']:
            ev['cap'] = 1
            ev['l2a'] = z
            chr_ = cs['hr'] if cs and cs['hr'] else None
            ev['l2b'] = ('דופק %d מול %d (%s)' % (rnd(P['hr']), rnd(chr_), dm(cs['date']))) if P['hr'] and chr_ else hr
            plan = 'בלי מד כוח, לפי דופק'
    elif sp == 'R':
        pace = ms(P['pace']) if P['pace'] else ''
        ev['l1'] = [(dur, 0), (km, 0), (pace, 0), (hr, 0), (load, 1)]
        tgt = re.search(r'(\d{1,2}):(\d{2})', P['name'])
        tgt = int(tgt.group(1)) * 60 + int(tgt.group(2)) if tgt else None
        R = [r for r in reps(P, c.laps) if r['pace']] if P['cat'] == 'intervals' else []
        if P['cat'] == 'intervals' and len(R) >= 2:
            ps = [r['pace'] for r in R]
            mean = sum(ps) / len(ps)
            mm = med([r['m'] for r in R])
            same = all(abs(r['m'] - mm) <= .05 * mm for r in R)
            ev['l1'][2] = ('%dx%d' % (len(R), rnd(mm / 100) * 100) if same else '%d חזרות' % len(R), 0)
            rng = (max(ps) - min(ps)) / mean * 100
            slow = ((sum(ps[-2:]) / 2) / (sum(ps[:2]) / 2) - 1) * 100 if len(ps) >= 4 else 0
            hrs = [r['hr'] for r in R if r['hr']]
            if tgt:
                ev['l2a'] = 'חזרות %s ממוצע (יעד %s)' % (ms(mean), ms(tgt))
                gain = (tgt - mean) / tgt * 100
                if abs(gain) > 3:
                    thr_fail.append('ממוצע %s, %s מהיעד' % (ms(mean), pct(-gain)))
                dev = 'כל החזרות ב-±%d שנ\' מהיעד' % rnd(max(abs(p - tgt) for p in ps))
            else:
                prev = None
                for s in C:
                    R2 = [r for r in reps(s, c.laps) if r['pace']]
                    if R2 and abs(med([r['m'] for r in R2]) - mm) <= .05 * mm:
                        prev = (s, sum(r['pace'] for r in R2) / len(R2)); break
                if prev:
                    gain = (prev[1] - mean) / prev[1] * 100
                    ev['l2a'] = 'חזרות %s ממוצע מול %s (%s)' % (ms(mean), ms(prev[1]), dm(prev[0]['date']))
                    ev['cmp'] = prev[0]
                else:
                    gain, ev['l2a'] = None, 'חזרות %s ממוצע' % ms(mean)
                dev = 'טווח %d שנ\'' % rnd(max(ps) - min(ps))
            ev['l2b'] = 'טווח %s-%s' % (ms(min(ps)), ms(max(ps)))
            if rng > 4:
                thr_fail.append('טווח %.1f%% בין החזרות, מעל 4%%' % rng)
            if slow > 3:
                thr_fail.append('האטה %s בחזרות' % pct(slow))
            plan = strong_type = dev + (', בלי האטה' if slow <= 0 else ', האטה %s' % pct(slow)) + (
                ', דופק %d-%d' % (rnd(min(hrs)), rnd(max(hrs))) if hrs else '')
            vol_up, cs = False, None
        elif P['cat'] == 'race' and P['pace'] and P['km']:
            best = next(p for p in PB if P['km'] < p[0])
            gain = (best[1] - P['pace']) / best[1] * 100
            ev['l2a'] = 'קצב %s מול שיא %s (%s)' % (pace, ms(best[1]), best[2])
            ev['l2b'] = ef_txt
            plan = strong_type = ('שיא! %s מול %s' if P['pace'] < best[1] else '%s מול שיא %s') % (pace, ms(best[1]))
            gain = 3 if P['pace'] < best[1] else min(gain, 0)
            vol_up = False
        else:
            if g == 'reasy':
                ev['l2a'], ev['l2b'] = z, ef_txt
                if P['z12'] is not None and not bad and P['z12'] < 80:
                    thr_fail.append('רק %d%% קל, מתחת ל-80%%' % rnd(P['z12']))
                plan = ', '.join(x for x in (z, hr) if x)
            elif g == 'long':
                ev['l2a'], ev['l2b'] = ef_txt, dct
                if P['z12'] is not None and not bad and P['z12'] < 70:
                    thr_fail.append('רק %d%% קל, מתחת ל-70%%' % rnd(P['z12']))
                plan = ', '.join(x for x in (z, dct) if x)
            else:
                ev['l2a'] = ef_txt
                if tgt and P['pace']:
                    ev['l2b'] = 'קצב %s מול יעד %s' % (pace, ms(tgt))
                    if abs(P['pace'] - tgt) > 5:
                        thr_fail.append('קצב %s, %+d שנ\' מהיעד' % (pace, rnd(P['pace'] - tgt)))
                plan = ef_txt
    else:  # swim
        ev['l1'] = [(dur, 0), (km, 0), (ms(P['pace']) + '/100' if P['pace'] else '', 0), (load, 1)]
        R = reps(P, c.laps)
        by = {}
        for r in R:
            if r['m'] and r['pace']:
                by.setdefault(rnd(r['m'] / 25.0) * 25, []).append(r)
        R2 = {}
        if cs:
            for r in reps(cs, c.laps):
                if r['m'] and r['pace']:
                    R2.setdefault(rnd(r['m'] / 25.0) * 25, []).append(r)
        dist = sorted(by, key=lambda d: (d in R2, d * len(by[d])), reverse=True)
        pv = lambda L: sum(r['sec'] for r in L) / sum(r['m'] for r in L) * 100
        if dist:
            d0 = dist[0]
            a = pv(by[d0])
            if d0 in R2:
                b = pv(R2[d0]); rch = chg(a, b)
                ev['l2a'] = "%d מ': %s מול %s (%s) %s" % (d0, ms(a), ms(b), dm(cs['date']), pct(rch))
                gain, ch = -rch, rch
            else:
                ev['l2a'] = "%d מ': %s" % (d0, ms(a))
            if c.thr.get('css'):
                plan = "%d מ' ב-CSS %+d שנ'" % (d0, rnd(a - c.thr['css']))
        if P['pace']:
            ev['l2b'] = 'כללי %s' % ms(P['pace']) + (' מול %s' % ms(cs['pace']) if cs and cs['pace'] else '')
        plan = plan or ('קצב %s/100' % ms(P['pace']) if P['pace'] else '')

    # abnormal improvement: >8% better than the median of the last 4 of the type
    last4 = [s for s in c.rows if s['sp'] == sp and grp(s) == g and s['ord'] < P['ord'] and (sp == 'S' or env(s) == env(P))][-4:]
    mv = med([E(s) for s in last4 if E(s) is not None])
    if v is not None and mv and len([s for s in last4 if E(s) is not None]) >= 2:
        imp = chg(v, mv) if hi else -chg(v, mv)
        if imp > 8:
            hyp = ('אורך בריכה ב-Garmin נכון?' if sp == 'S' else 'מאוורר?' if env(P) == 'home' else
                   'GPS?' if sp == 'R' else 'טמפרטורה?')
            ev['check'] = 'שיפור חריג של %d%% - %s' % (rnd(imp), hyp)
    if bad and sp in 'RB' and g not in REPS_IF and P['cat'] not in ('intervals', 'race', 'ftp'):
        ev['check'] = 'דופק %d לא סביר ל-IF %.2f' % (rnd(P['hr']), P['IF'] or 0)
        ev['l2a'], ev['l2b'] = ('IF %.2f' % P['IF'] if P['IF'] else ''), ''
    if bad:
        ev['cap'] = 1

    ev['dc'] = dc
    if dc is not None and dc > 10:
        ev['hard'] = 'decoupling %s, מעל 10%%' % pct(dc)
    if P['cat'] in EASY and P['z12'] is not None and not bad and P['z12'] < 60:
        ev['hard'] = 'רק %d%% קל, מתחת ל-60%%' % rnd(P['z12'])
    if dc is not None and 5 <= dc <= 10:
        ev['warn'].append('decoupling %s, מעל 5%%' % pct(dc))
    if gain is not None and gain < -3 and P['cat'] not in ('intervals', 'race', 'ftp'):
        ev['warn'].append('%s %s מול %s' % ('קצב' if sp == 'S' else 'EF', pct(ch), dm(cs['date']))
                          if cs else 'ירידה %s' % pct(gain))
    ev['warn'] += thr_fail
    bo = best_of(P, C, E, hi) if g not in REPS_IF and P['cat'] not in ('intervals', 'race', 'ftp') else ''
    if gain is not None and (gain >= 3 or (vol_up and gain >= -2)) and (dc is None or dc < 5) and not thr_fail:
        if strong_type:
            ev['strong'] = strong_type
        elif gain >= 3:
            ev['strong'] = '%s %s מול %s' % ('קצב' if sp == 'S' else 'EF', pct(ch), dm(cs['date']))
        else:
            ev['strong'] = "%+d דק'" % dmin + (' בדופק נמוך יותר' if P['hr'] and cs['hr'] and P['hr'] < cs['hr'] else '') if dmin else \
                'עצימות %s' % pct(chg(P['np'], cs['np']) if sp == 'B' and P['np'] and cs['np'] else 0)
        ev['strong'] += bo if 'הכי טוב' in bo else ''
    elif gain is None and 'הכי טוב' in bo and not thr_fail and (dc is None or dc < 5):
        ev['strong'] = (strong_type or plan or 'בלי חריגה') + bo
    ev['plan'] = (plan or 'בלי חריגה') + bo
    if sp == 'B' and env(P) == 'home' and dc is not None and dc > 7:
        for k in ('hard', 'plan'):
            if ev.get(k):
                ev[k] += ' - מאוורר?'
        if ev['warn']:
            ev['warn'][0] += ' - מאוורר?'
    ev['title'] = '%s %s' % (SPN[sp], M.CAT.get(P['cat'], P['cat']))
    return ev


def eval_brick(u, c):
    Bs = [s for s in u['members'] if s['sp'] == 'B']
    R = u['main']
    B = merged(Bs)
    ev = {'P': R, 'cmp': None, 'warn': [], 'title': 'Brick'}
    dc = dcof(R, c)
    ev['dc'] = dc
    C = [s for s in candidates(R, c, 'brick') if s['pace']]
    cs = pick(R, C)
    ev['cmp'] = cs
    ev['l1'] = [('%s אופניים' % hm(B['min']) + (' NP %dW' % rnd(B['np']) if B['np'] else ''), 0),
                ('ריצה' + (' %.1f ק"מ' % R['km'] if R['km'] else '') + (' %s' % ms(R['pace']) if R['pace'] else ''), 0),
                ('דופק %d' % rnd(R['hr']) if R['hr'] else '', 0)]
    ev['l2b'] = 'decoupling ' + pct(dc) if dc is not None else ''
    gain = None
    if R['pace']:
        if cs:
            gain = (cs['pace'] - R['pace']) / cs['pace'] * 100
            ev['l2a'] = 'ריצה %s מול %s (%s)' % (ms(R['pace']), ms(cs['pace']), dm(cs['date']))
        else:
            gain = (BRICK_PACE - R['pace']) / BRICK_PACE * 100
            ev['l2a'] = "ריצה מול יעד %s: %+d שנ'" % (ms(BRICK_PACE), rnd(R['pace'] - BRICK_PACE))
    L = [l for l in laps_of(R, c.laps) if l['m']]
    if L and L[-1]['m'] < .5 * med([l['m'] for l in L]):
        L = L[:-1]
    slow = None
    if len(L) >= 3:
        k = max(1, rnd(len(L) / 3.0))
        p = lambda X: sum(l['sec'] for l in X) / sum(l['m'] for l in X)
        slow = (p(L[-k:]) / p(L[:-k]) - 1) * 100
    thr_fail = []
    if dc is not None and dc > 10:
        ev['hard'] = 'decoupling %s, מעל 10%%' % pct(dc)
    elif dc is not None and dc >= 8:
        thr_fail.append('decoupling %s, מעל 8%% של Brick' % pct(dc))
    if slow is not None and slow > 4:
        thr_fail.append('האטה %s בשליש האחרון, מעל 4%%' % pct(slow))
    rt = c.thr.get('run')
    if rt and R['pace']:
        q = rt / R['pace'] * 100
        if not 73 <= q <= 88:
            thr_fail.append('קצב %d%% מסף, מחוץ ל-73-88%%' % rnd(q))
    if gain is not None and gain < -3:
        ev['warn'].append('ריצה %s מהיעד' % pct(-gain) if not cs else 'ריצה %s מול %s' % (pct(-gain), dm(cs['date'])))
    ev['warn'] += thr_fail
    plan = ('האטה %s בשליש האחרון, בתוך 4%%' % pct(slow)) if slow is not None else 'בלי חריגה'
    if rt and R['pace']:
        plan += ', %d%% מסף' % rnd(rt / R['pace'] * 100)
    ev['plan'] = plan
    if gain is not None and gain >= 3 and (dc is None or dc < 8) and not thr_fail:
        ev['strong'] = plan
    if hr_bad(R) or any(hr_bad(x) for x in Bs):
        ev['cap'] = 1
    return ev


def decide(ev):
    if ev.get('red'):
        return 'לעצור', ev['red']
    if ev.get('hard'):
        return 'קשה מדי', ev['hard']
    if ev.get('check'):
        return 'לבדוק', ev['check']
    if ev.get('warn'):
        return 'לשים לב', ev['warn'][0]
    if ev.get('strong') and not ev.get('cap'):
        return 'חזק', ev['strong']
    return 'כמתוכנן', ev.get('plan') or 'בלי חריגה'


def record(P, c):
    """Highest load of the last 365 days."""
    lo = M.add(P['date'], -365)
    prev = [s['load'] for s in c.rows if lo <= s['date'] and s['ord'] < P['ord'] and s['load'] is not None]
    return bool(prev) and P['load'] > max(prev)


# ---------- context line (4), red flags, actions ----------
PEN = [('HRV שבועי', 12), ('דופק מנוחה ▲ יומיים', 15), ('שינה קצרה ', 22), ('שינה קצרה', 12), ('שינה מתחת', 5),
       ('ציון שינה', 5), ('Body Battery נמוך', 12), ('Body Battery', 4), ('צורה ▲', 4)]


def body_state(u, c):
    """Morning readiness, red flag, load after the session, the night before."""
    d = u['main']['date']
    r = c.ready(d)
    DM, G = c.DM, c.G
    row = DM.get(d) or {}
    out = {'items': [], 'trig': False, 'red': ''}
    if r:
        why = r['why']
        if 'HRV שבועי ▼' in why and 'דופק מנוחה ▲ יומיים' in why:
            out['red'] = 'הגוף: HRV שבועי %d נמוך + דופק מנוחה %d יומיים' % (rnd(row.get('h7') or 0), rnd(r['rhr'] or 0))
        n3 = next((w for w in why if w.startswith('שינה קצרה') and 'לילות' in w), None)
        if n3 and not out['red']:
            out['red'] = 'הגוף: שינה מתחת ל-6 ב-%s מ-3 לילות' % n3.split()[2]
    shown_sleep = False
    if r and r['score'] < 75:
        def pen(w):
            if w.startswith('HRV הלילה'):
                return 10 if r['hrv'] is not None and row.get('bm') is not None and row.get('bs') and r['hrv'] < row['bm'] - row['bs'] else 5
            if w == 'דופק מנוחה ▲':
                return 6 if r['rhr'] is not None and row.get('rb') is not None and r['rhr'] >= row['rb'] + 5 else 3
            return next((p for k, p in PEN if w.startswith(k)), 0)

        def txt(w):
            g = G.get(d) or {}
            if w.startswith('HRV שבועי'):
                return 'HRV שבועי %d נמוך' % rnd(row.get('h7') or 0)
            if w.startswith('HRV הלילה'):
                n = 0
                for i in range(14):
                    x = M.add(d, -i); rr = DM.get(x) or {}
                    hv = M.nz((G.get(x) or {}).get('hrv'), rr.get('hrv'))
                    if hv is None or rr.get('bm') is None or not rr.get('bs') or hv >= rr['bm'] - .5 * rr['bs']:
                        break
                    n += 1
                return 'HRV %d נמוך' % rnd(r['hrv']) + (' יום %d' % n if n >= 2 else '')
            if w.startswith('דופק מנוחה'):
                return 'דופק מנוחה %d %s' % (rnd(r['rhr'] or 0), 'יומיים' if 'יומיים' in w else 'גבוה')
            if w.startswith('שינה'):
                return 'שינה %s' % hm(r['sleep'] * 60) + (', %s לילות קצרים' % w.split()[2] if 'לילות' in w else '') if r['sleep'] else ''
            if w.startswith('ציון שינה'):
                return 'ציון שינה %d' % g['sleepScore'] if g.get('sleepScore') is not None else ''
            if w.startswith('Body Battery'):
                return 'Body Battery %d' % g['bbHi'] if g.get('bbHi') is not None else ''
            if w.startswith('צורה'):
                return 'צורה עולה אבל הגוף לא'
            return ''
        W = [(i, w) for i, w in enumerate(r['why']) if 'TSB' not in w and 'ACWR' not in w]
        top = sorted(sorted(W, key=lambda iw: (-pen(iw[1]), iw[0]))[:2])
        T = [txt(w) for _, w in top if txt(w)]
        shown_sleep = any(w.startswith('שינה') for _, w in top)
        out['items'].append('בוקר: ' + (' · '.join(T) if T else 'מוכנות %d' % r['score']))
        out['trig'] = True
    m0, m1, acwr = form(u, c)
    if m1 is not None and m1 < -30:
        out['items'].append('צורה %d: עייף מדי' % rnd(m1)); out['trig'] = True
    elif acwr is not None and acwr > 1.3:
        out['items'].append('ACWR %.2f: %s' % (acwr, 'סיכון' if acwr > 1.5 else 'לא להוסיף נפח')); out['trig'] = True
    if r and r['sleep'] is not None and r['sleep'] < 6 and not shown_sleep:
        out['items'].append('שינה %s' % hm(r['sleep'] * 60)); out['trig'] = True
    if out['trig'] and m0 is not None and m1 is not None and m0 - m1 >= 15:
        out['items'].append('צורה %+d (בבוקר %+d)' % (rnd(m1), rnd(m0)))
    out['items'] = out['items'][:3]
    return out


def form(u, c):
    """TSB in the morning and after this session (Intervals model from the day before; the day's row when it already has the load)."""
    d = u['main']['date']
    p = c.DM.get(M.add(d, -1))
    if not p or p['ctl'] is None or p['atl'] is None:
        return None, None, None
    kc_, ka = math.exp(-1 / 42.0), math.exp(-1 / 7.0)
    c0, a0 = p['ctl'] * kc_, p['atl'] * ka
    day = [s for s in c.rows if s['date'] == d and s['sp'] != 'W']
    upto = [s for s in day if s['ord'] <= u['members'][-1]['ord']]
    L = sum(s['load'] or 0 for s in upto)
    c1, a1 = c0 + L * (1 - kc_), a0 + L * (1 - ka)
    r = c.DM.get(d)
    if len(upto) == len(day) and L and r and r['ctl'] is not None and r['atl'] is not None and r['atl'] >= a0 + .5 * (a1 - a0):
        c1, a1 = r['ctl'], r['atl']
    return c0 - a0, c1 - a1, (a1 / c1 if c1 else None)


def pain(u, c):
    keys = [s['key'] for s in u['members']]
    if any(PAIN.search(s['name'] or '') for s in u['members']):
        return True
    for n in c.notes:
        t = json.dumps(n, ensure_ascii=False)
        if any(k in t or k[5:] in t or k.replace(' ', '_').replace('|', '_') in t for k in keys) and PAIN.search(t):
            return True
    return False


def fuel(u, c):
    mins = sum(s['min'] for s in u['members'])
    if mins <= 90:
        return ''
    k = [c.kcal.get(s['key'][5:], c.kcal.get(s['key'])) for s in u['members']]
    k = [x for x in k if x]
    return "תדלוק: %d-%d ג' פחמימות" % (rnd(mins / 10.0) * 10, rnd(mins * 1.5 / 10.0) * 10) + (' · %s קק"ל' % kc(sum(k)) if k else '')


# ---------- assembling and length limits ----------
def fit_title(t, short):
    if len(t) <= T_MAX:
        return t
    if len(short) <= T_MAX:
        return short
    return short[:T_MAX - 3] + '...'


def fit(l1, l2a, l2b, l3, l4, l4_tail, l5, extra='', suffix=''):
    """Join the 5 lines within 250 chars (lines 1+2 within 120). Order of cuts per spec 5; line 5 stays."""
    l1, l4 = list(l1), list(l4)

    def build():
        a = ' · '.join(t for t, _ in l1 if t)
        b = ' · '.join(x for x in (l2a, l2b) if x)
        d = ' · '.join(l4 + ([l4_tail] if l4 and l4_tail else [])) if l4 else ''
        return [a, b, l3, d, l5 + suffix]

    body = lambda: '\n'.join(x for x in build() if x)
    while len(body()) > B_MAX and l4:
        if '(בבוקר' in l4[-1]:
            l4[-1] = l4[-1].split(' (בבוקר')[0]
        else:
            l4.pop()
    if len(body()) > B_MAX or len(build()[0]) + len(build()[1]) > L12_MAX:
        l2b = ''
    if len(body()) > B_MAX or len(build()[0]) + len(build()[1]) > L12_MAX:
        l1 = [(t, k) for t, k in l1 if not k]
    if len(build()[0]) + len(build()[1]) > L12_MAX:
        cut = L12_MAX - len(build()[1]) - 3
        l1 = [(build()[0][:max(0, cut)] + '...', 0)]
    if len(body()) > B_MAX and len(l3) > 40:
        l3 = l3[:39].rstrip() + '...'
    if len(body()) > B_MAX:
        over = len(body()) - B_MAX
        l3 = l3[:max(10, len(l3) - over - 3)].rstrip() + '...'
    if len(body()) > B_MAX:
        l2a = l2a[:max(0, len(l2a) - (len(body()) - B_MAX) - 3)] + '...'
    if extra and len(body()) + len(extra) <= B_MAX:
        l5 += extra
    return body()


def sid(key):
    return '%s_%s_%s' % ((key[:10],) + tuple(key[11:].split('|')))


def render(u, c):
    ev = evaluate(u, c)
    bs = body_state(u, c)
    if bs['red']:
        ev['red'] = bs['red']
    verdict, why = decide(ev)
    title = fit_title('%s · %s' % (ev['title'], verdict), '%s · %s' % (ev['title'].split(' ')[0], verdict))
    l3 = '%s: %s' % (verdict, why)
    main = u['main']
    run = main['sp'] == 'R'
    fast = run and (main['cat'] in FAST or (main['pace'] or 999) < 290)
    acts, extra = [], ''
    p = pain(u, c)
    if p:
        acts.append('כאב נרשם: כאב חד או מתמשך = רופא')
    elif bs['red']:
        acts.append('דגל אדום: לעדכן את טל')
    else:
        f = fuel(u, c)
        if f:
            acts.append(f); extra = ' · לרשום מה נכנס'
        elif verdict == 'קשה מדי' and not bs['trig']:
            acts.append('גוף עייף')
        else:
            acts.append('לרשום בהערה')
    suffix = (' · אכילס?' if run else '') + (' · כאב בצד? דקה + צד' if fast else '')
    body = fit(ev['l1'], ev.get('l2a') or '', ev.get('l2b') or '', l3, bs['items'], 'גוף עייף' if bs['trig'] else '',
               acts[0], extra=extra, suffix=suffix)
    i = sid(u['key'])
    return {'title': title, 'body': body, 'verdict': verdict, 'key': u['key'], 'keys': [s['key'] for s in u['members']],
            'url': SITE + '?s=' + urllib.parse.quote(i) + '#sessions', 'tag': 'post-' + i}


# ---------- sending ----------
def payload(m):
    return json.dumps({'title': m['title'], 'body': m['body'], 'url': m['url'], 'tag': m['tag']}, ensure_ascii=False)


def senders():
    out = []
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    if topic:
        def ntfy(m):
            urllib.request.urlopen(urllib.request.Request(
                'https://ntfy.sh/', method='POST', headers={'Content-Type': 'application/json'},
                data=json.dumps({'topic': topic, 'title': m['title'], 'message': m['body'], 'priority': 3,
                                 'tags': [m['tag']], 'click': m['url']}).encode()), timeout=20).read()
        out.append(ntfy)
    sub, key = os.environ.get('WEBPUSH_SUB', '').strip(), os.environ.get('VAPID_PRIVATE', '').strip()
    if sub and key:
        def webpush(m):
            from pywebpush import webpush as wp
            from py_vapid import Vapid02
            v = Vapid02(private_key=M.vapid_key(key))
            wp(subscription_info=json.loads(sub), data=payload(m), vapid_private_key=v,
               vapid_claims={'sub': 'mailto:israman-113@users.noreply.github.com'}, ttl=12 * 3600, headers={'Urgency': 'normal'})
        out.append(webpush)
    return out


def due(c, post):
    """Units to push now: new, finished within 36 h, not strength, rides 40' after their end (a run may still follow)."""
    now = c.now
    out = []
    for u in c.units:
        if u['main']['sp'] == 'W' or u['key'] in post:
            continue
        end = u['end']
        if end > now or now - end > dt.timedelta(hours=36):
            continue
        if u['members'][-1]['sp'] == 'B' and now < end + dt.timedelta(minutes=40):
            continue
        out.append(u)
    return sorted(out, key=lambda u: u['end'])[:3]


def run(c, state, send):
    """One pass. Returns the new state; send(m) -> True when delivered."""
    st = dict(state or {})
    post = list(st.get('post') or [])
    if not post:   # first run: everything already there counts as sent
        st['post'] = sorted(s['key'] for u in c.units for s in u['members'])[-60:]
        return st
    if c.now.hour >= 23 or c.now.hour < 6:
        return st
    for u in due(c, set(post)):
        try:
            m = render(u, c)
        except Exception as e:
            print('post: %s render failed %s' % (u['key'], type(e).__name__)); continue
        if send(m):
            post += [s['key'] for s in u['members'] if s['key'] not in post]
            print('post: sent', m['tag'])
    st['post'] = post[-60:]
    return st


def thresholds():
    """Run threshold pace and swim CSS (sec per km / per 100 m) from Intervals sport settings; {} when not available."""
    key, ath = os.environ.get('INTERVALS_API_KEY', '').strip(), os.environ.get('INTERVALS_ATHLETE_ID', '').strip()
    if not key or not ath:
        return {}
    import base64
    try:
        req = urllib.request.Request('https://intervals.icu/api/v1/athlete/%s/sport-settings' % ath, headers={
            'Authorization': 'Basic ' + base64.b64encode(('API_KEY:' + key).encode()).decode(),
            'User-Agent': 'israman-post/1.0', 'Accept': 'application/json'})
        S = json.load(urllib.request.urlopen(req, timeout=20))
    except Exception as e:
        print('post: sport settings unavailable (%s)' % type(e).__name__)
        return {}
    out = {}
    for s in S if isinstance(S, list) else []:
        t, tp = s.get('types') or [], s.get('threshold_pace')
        if not tp:
            continue
        if 'Run' in t and 'run' not in out:
            out['run'] = 1000.0 / tp
        if 'Swim' in t and 'css' not in out:
            out['css'] = 100.0 / tp
    return out


def now_il():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo('Asia/Jerusalem')).replace(tzinfo=None)
    except Exception:
        return dt.datetime.utcnow() + dt.timedelta(hours=2)


def load_ctx(site, thr):
    rd = lambda f, d: json.load(open(os.path.join(site, f))) if os.path.exists(os.path.join(site, f)) else d
    return Ctx(rd('data.json', {}), rd('garmin.json', {}), rd('streams.json', {}), rd('kcal.json', {}), now_il(), thr)


def main(argv):
    site = os.environ.get('SITE_DIR', 'site')
    if '--dry' in argv or '--dry-last' in argv:
        c = load_ctx(site, thresholds())
        if '--dry' in argv:
            U = [c.unit(argv[argv.index('--dry') + 1])]
        else:
            n = int(argv[argv.index('--dry-last') + 1])
            U = [u for u in c.units if u['main']['sp'] != 'W'][-n:]
        for u in U:
            if not u:
                print('no such session'); continue
            m = render(u, c)
            print('%s\n%s\n%s\n%s\n' % (u['key'], m['title'], m['body'], m['url']))
        return
    S = senders()
    if not S:
        print('post: no channel configured, skipped'); return
    path = os.path.join(site, 'notify.json')
    try:
        state = json.load(open(path))
    except Exception:
        state = {}
    c = load_ctx(site, None)

    def send(m):
        ok = M.deliver(m, S)
        if ok:
            try:
                M.record('post', m, os.path.join(site, 'push.json'))
            except Exception as e:
                print('post: record failed', type(e).__name__)
        return ok
    if state.get('post') and due(c, set(state['post'])):
        c.thr = thresholds()
    new = run(c, state, send)
    if new != state:
        json.dump(new, open(path, 'w'), ensure_ascii=False)


if __name__ == '__main__':
    main(sys.argv[1:])
