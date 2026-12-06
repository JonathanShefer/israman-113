"""Cloud sync for the shareable site. Runs in GitHub Actions (or locally).
Pulls Intervals (sessions, laps, 10s streams, calories, wellness) and Garmin (daily data)
and merges them into site/*.json. Sources and dedup rules: SOURCES.md.
Env: INTERVALS_API_KEY, INTERVALS_ATHLETE_ID, GARMIN_API_KEY, DAYS (default 10), GDAYS (default 3)."""
import datetime as dt, json, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = lambda *p: os.path.join(ROOT, 'site', *p)
def load(f, d):
    try:
        return json.load(open(S(f)))
    except Exception:
        return d
def save(f, o):
    json.dump(o, open(S(f), 'w'), separators=(',', ':'), ensure_ascii=False)
def run(script, arg):
    env = dict(os.environ, MAX_DAYS='370', TEMPS_CACHE=S('temps.json'))
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'sync', script), str(arg)], capture_output=True, text=True, env=env, timeout=3000)
    lines = [l for l in r.stdout.strip().split('\n') if l.strip()]
    try:
        return json.loads(lines[-1])
    except Exception:
        return {'ok': False, 'error': (r.stderr or r.stdout)[-300:]}
def key(row):
    f = row.split('|')
    return f[0] + '|' + f[1]
def merge_row(old, new):
    a, b = old.split('|'), new.split('|')
    n = max(len(a), len(b))
    a += [''] * (n - len(a)); b += [''] * (n - len(b))
    return '|'.join(y if y != '' else x for x, y in zip(a, b))
def purge(snap, st, kc):
    # rows are keyed MM-DD without a year: anything after today is last year's data, drop it
    t = dt.date.today().strftime('%m-%d')
    fut = lambda k: k[:5].replace('_', '-') > t
    for c in ('inc', 'laps'):
        for d in snap.get('cols', {}).get(c, []):
            if d.get('id') != 'gh':
                continue
            x = d['data']
            if 'acts' in x: x['acts'] = [r for r in x['acts'] if not fut(r)]
            if 'rows' in x: x['rows'] = [r for r in x['rows'] if not fut(r)]
            if 'well' in x: x['well'] = [w for w in (';'.join(e for e in s.split(';') if not fut(e)) for s in x['well']) if w]
    for k in [k for k in st.get('s', {}) if fut(k)]: del st['s'][k]
    for k in [k for k in kc if fut(k)]: del kc[k]
def main():
    rep = {'at': dt.datetime.utcnow().isoformat() + 'Z'}
    snap = load('data.json', {'docs': {}, 'cols': {}})
    cols = snap.setdefault('cols', {})
    # ---- coach app snapshot (site/app.json, uploaded by the scheduled task after each coach update) ----
    # docs and collections written in the app (coach texts, chat, answers, fuel, stitch, notes, inc, laps, fixes)
    # replace the site's copies, so the site always shows what the app shows. The cloud's own "gh" rows stay.
    app = load('app.json', None)
    if app and app.get('at', '') > snap.get('appAt', ''):
        docs = snap.setdefault('docs', {})
        for k, v in (app.get('docs') or {}).items():
            if k == 'fix/main':
                fx = docs.setdefault('fix/main', {'sleep': {}}); fx.setdefault('sleep', {}).update((v or {}).get('sleep') or {})
            else:
                docs[k] = v
        for c, lst in (app.get('cols') or {}).items():
            cols[c] = [d for d in lst if d.get('id') != 'gh'] + [d for d in cols.get(c, []) if d.get('id') == 'gh']
        snap['appAt'] = app['at']
        rep['app'] = app['at']
    # ---- Intervals ----
    o = run('intervals_sync.py', int(os.environ.get('DAYS', '10')))
    rep['intervals'] = o.get('ok'), o.get('error')
    if o.get('ok'):
        inc = cols.setdefault('inc', [])
        gh = next((d for d in inc if d.get('id') == 'gh'), None)
        if not gh:
            gh = {'id': 'gh', 'data': {'acts': [], 'well': []}}; inc.append(gh)
        acts = {key(r): r for r in gh['data'].get('acts', [])}
        for r in o.get('acts', []):
            k = key(r); acts[k] = merge_row(acts[k], r) if k in acts else r
        gh['data']['acts'] = sorted(acts.values())
        gh['data']['date'] = dt.date.today().isoformat()
        if o.get('well'):
            gh['data']['well'] = [w for w in gh['data'].get('well', []) if w] + [o['well']]
            gh['data']['well'] = gh['data']['well'][-30:]
        rep['acts'] = len(o.get('acts', []))
        if o.get('fix'):
            fx = snap.setdefault('docs', {}).setdefault('fix/main', {'sleep': {}})
            fx.setdefault('sleep', {}).update({d: v['sleepH'] for d, v in o['fix'].items()})
            rep['fix'] = len(o['fix'])
        lp = cols.setdefault('laps', [])
        gl = next((d for d in lp if d.get('id') == 'gh'), None)
        if not gl:
            gl = {'id': 'gh', 'data': {'rows': []}}; lp.append(gl)
        L = {r.split('#')[0]: r for r in gl['data']['rows'] if '#' in r}
        for k, v in (o.get('laps') or {}).items():
            L[k] = k + '#' + v
        gl['data']['rows'] = sorted(L.values())
        st = load('streams.json', {'b': 10, 's': {}})
        st['s'].update(o.get('streams') or {}); save('streams.json', st)
        kc = load('kcal.json', {}); kc.update(o.get('kcal') or {}); save('kcal.json', kc)
    # ---- Garmin ----
    if os.environ.get('GARMIN_API_KEY') or os.path.exists(os.path.expanduser('~/.config/intervals/garmin.env')):
        g = run('garmin_sync.py', int(os.environ.get('GDAYS', '3')))
        rep['garmin'] = g.get('ok'), g.get('error')
        if g.get('ok'):
            gj = load('garmin.json', {'ok': True, 'd': {}}); gj.setdefault('d', {}).update(g.get('d') or {}); save('garmin.json', gj)
            rep['gdays'] = len(g.get('d') or {})
    st = load('streams.json', {'b': 10, 's': {}}); kc = load('kcal.json', {})
    purge(snap, st, kc); save('streams.json', st); save('kcal.json', kc)
    snap['at'] = rep['at']
    save('data.json', snap)
    save('status.json', rep)
    print(json.dumps(rep, ensure_ascii=False))
if __name__ == '__main__':
    main()
