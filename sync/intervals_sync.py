#!/usr/bin/env python3
"""Read-only pull from intervals.icu for the ISRAMAN app's sync button.

Usage: intervals_sync.py [days=10]
Prints one JSON object: {"ok":true,"acts":[rows],"well":"chunk","from":..,"to":..}
Rows use the app's formats (see CLAUDE.md section 4). The API key stays in
~/.config/intervals/.env and is never printed. GET requests only.
Runs on the Mac's /usr/bin/python3 (3.9), standard library only.
"""
import base64, datetime as dt, json, os, re, sys, time, urllib.error, urllib.request

ENV = os.path.expanduser('~/.config/intervals/.env')


def fail(msg):
    print(json.dumps({'ok': False, 'error': msg}, ensure_ascii=False))
    sys.exit(1)


def conf():
    c = {}
    if os.environ.get('INTERVALS_API_KEY') and os.environ.get('INTERVALS_ATHLETE_ID'):
        return {'INTERVALS_API_KEY': os.environ['INTERVALS_API_KEY'], 'INTERVALS_ATHLETE_ID': os.environ['INTERVALS_ATHLETE_ID']}
    try:
        for line in open(ENV):
            if '=' in line:
                k, v = line.strip().split('=', 1)
                c[k] = v
    except OSError:
        fail('missing ' + ENV)
    if not c.get('INTERVALS_API_KEY') or not c.get('INTERVALS_ATHLETE_ID'):
        fail('missing key or athlete id in ' + ENV)
    return c


C = None


def streams10(aid):
    """10-second bins of HR, speed (cm/s) and watts, for the comparison charts. Never fails the sync."""
    global C
    C = C or conf()
    try:
        u = 'https://intervals.icu/api/v1/activity/%s/streams.json?types=time,heartrate,velocity_smooth,watts' % aid
        h = {'User-Agent': 'israman-sync/1.0', 'Accept': 'application/json',
             'Authorization': 'Basic ' + base64.b64encode(('API_KEY:' + C['INTERVALS_API_KEY']).encode()).decode()}
        S = json.load(urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=25))
    except Exception:
        return None
    d = {s.get('type'): s.get('data') for s in S if isinstance(s, dict)}
    t = d.get('time') or []
    if not t:
        return None
    n = int(t[-1] // 10) + 1
    out = {}
    for k, o, m in (('heartrate', 'h', 1), ('velocity_smooth', 'v', 100), ('watts', 'w', 1)):
        arr = d.get(k)
        if not arr:
            continue
        acc = [[0.0, 0] for _ in range(n)]
        for i, tt in enumerate(t):
            v = arr[i] if i < len(arr) else None
            if v is not None:
                b = acc[int(tt // 10)]
                b[0] += v
                b[1] += 1
        out[o] = [int(round(s / c * m)) if c else None for s, c in acc]
    return out or None


def get(url, auth=True):
    global C
    h = {'User-Agent': 'israman-sync/1.0', 'Accept': 'application/json'}
    if auth:
        C = C or conf()
        h['Authorization'] = 'Basic ' + base64.b64encode(('API_KEY:' + C['INTERVALS_API_KEY']).encode()).decode()
    # 3 tries: one reset or timeout on one of the many per-activity calls used to drop the whole sync
    for i in range(3):
        last = i == 2
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=25))
        except urllib.error.HTTPError as e:
            if last or e.code not in (429, 500, 502, 503, 504):
                fail('HTTP %s from %s' % (e.code, url.split('?')[0].split('/api/')[0]))
        except Exception as e:  # network down, timeout
            if last:
                fail('network: %s' % type(e).__name__)
        time.sleep(2 + 3 * i)


def api(path, root=False, **q):
    global C
    C = C or conf()
    base = 'https://intervals.icu/api/v1/' + ('' if root else 'athlete/%s/' % C['INTERVALS_ATHLETE_ID'])
    return get(base + path + ('?' + '&'.join('%s=%s' % kv for kv in q.items()) if q else ''))


SPORT = {'Run': 'R', 'VirtualRun': 'R', 'TrailRun': 'R', 'Ride': 'B', 'VirtualRide': 'B', 'GravelRide': 'B',
         'MountainBikeRide': 'B', 'Swim': 'S', 'OpenWaterSwim': 'S', 'WeightTraining': 'W'}


def num(x, d=0):
    if x is None:
        return ''
    v = round(float(x), d)
    return str(int(v)) if d == 0 else ('%.*f' % (d, v))


def rint(x):
    return int(x + 0.5)


def z12(z):
    if not z or not sum(z):
        return None
    return rint((z[0] + z[1]) * 100.0 / sum(z))


def hard(z):
    return bool(z) and sum(z) > 0 and sum(z[3:5]) * 1.0 / sum(z) > 0.45


def cat(sp, a, mins, IF, z, prev_ride_end):
    n = (a.get('name') or '').lower()
    has = lambda *ws: any(w in n for w in ws)
    if sp == 'W':
        return 'strength'
    if sp == 'S':
        if mins >= 45:
            return 'swim_long'
        zz = z12(z)
        return 'swim_int' if zz is not None and zz < 80 else 'swim_easy'
    if sp == 'R':
        start = dt.datetime.fromisoformat(a['start_date_local'])
        if prev_ride_end and dt.timedelta(0) <= start - prev_ride_end <= dt.timedelta(minutes=45):
            return 'brick'
        if has('race', 'מבחן', 'תחרות', 'מרוץ', 'test'):
            return 'race'
        if has('interval', 'אינטרוול', 'פארטלק', 'fartlek', 'חזרות') or re.search(r'\d+\s*[x×]\s*\d+', n):
            return 'intervals'
        if has('tempo', 'טמפו'):
            return 'tempo'
        fast = (IF or 0) >= 0.88 or hard(z)
        if mins >= 80 or (a.get('distance') or 0) >= 15000:
            return 'long_fast' if fast else 'long'
        if mins < 35 and (IF or 0) < 0.75:
            return 'recovery'
        return 'grey' if fast else 'easy'
    # bike
    if has('ftp', 'ramp test'):
        return 'ftp'
    if has('israman', 'ישראמן', 'נטפים', 'eilat', 'אילת'):
        return 'sim'
    if has('vo2', 'firestarter'):
        return 'vo2'
    if has('threshold', 'סף') or (IF or 0) >= 0.85:
        return 'thr'
    if mins >= 110:
        return 'long_int' if (IF or 0) >= 0.72 else 'long_ride'
    if (IF or 0) >= 0.74:
        return 'ss'
    return 'endur'

GTYPE = {'virtual_ride': 'VirtualRide', 'indoor_cycling': 'VirtualRide', 'cycling': 'Ride', 'road_biking': 'Ride',
         'gravel_cycling': 'GravelRide', 'mountain_biking': 'MountainBikeRide', 'running': 'Run', 'treadmill_running': 'VirtualRun',
         'trail_running': 'TrailRun', 'lap_swimming': 'Swim', 'open_water_swimming': 'OpenWaterSwim', 'strength_training': 'WeightTraining'}


def same_start(a, b, tol=180):
    """Garmin and Intervals can start the same session up to a minute or so apart (GEOID rides)."""
    try:
        return abs((dt.datetime.fromisoformat(a[:19]) - dt.datetime.fromisoformat(b[:19])).total_seconds()) <= tol
    except ValueError:
        return a[:16] == b[:16]


def garmin_fill(old, today, have):
    """Sessions Intervals can't return (Strava-only imports come back empty): take them from Garmin Connect.
    Returns Intervals-shaped dicts tagged _g=(token, activityId). Never fails the sync."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import garmin_sync as G
        tok = G.token()
        L = G.get(tok, '/activitylist-service/activities/search/activities?startDate=%s&endDate=%s&limit=200' % (old, today)) or []
    except (Exception, SystemExit):
        return []
    out = []
    for g in L:
        t = GTYPE.get((g.get('activityType') or {}).get('typeKey'))
        st = (g.get('startTimeLocal') or '').replace(' ', 'T')
        if not t or not st or any(same_start(st, h) for h in have) or (g.get('movingDuration') or g.get('duration') or 0) < 480:
            continue
        z = [g.get('hrTimeInZone_%d' % i) or 0 for i in range(1, 6)]
        IF = g.get('intensityFactor')
        out.append({'type': t, 'start_date_local': st, 'name': g.get('activityName') or '',
                    'moving_time': g.get('movingDuration') or g.get('duration'), 'elapsed_time': g.get('duration'),
                    'trainer': t.startswith('Virtual'), 'distance': g.get('distance'), 'total_elevation_gain': g.get('elevationGain'),
                    'icu_training_load': g.get('trainingStressScore') or g.get('activityTrainingLoad'),
                    'average_heartrate': g.get('averageHR'), 'average_speed': g.get('averageSpeed'),
                    'icu_weighted_avg_watts': g.get('normPower'), 'icu_intensity': IF * 100 if IF else None,
                    'icu_hr_zone_times': z if sum(z) else None, 'calories': g.get('calories'), '_g': (tok, g.get('activityId'))})
    return out


def garmin_streams(tok, aid, dur):
    try:
        import garmin_sync as G
        d = G.get(tok, '/activity-service/activity/%s/details?maxChartSize=%d' % (aid, int((dur or 0) / 10) + 20)) or {}
        ix = {m['key']: m['metricsIndex'] for m in d.get('metricDescriptors') or []}
        rows = [r.get('metrics') for r in d.get('activityDetailMetrics') or []]
        if not rows or 'sumDuration' not in ix:
            return None
        n = int(max(r[ix['sumDuration']] or 0 for r in rows) // 10) + 1
        out = {}
        for k, o, m in (('directHeartRate', 'h', 1), ('directSpeed', 'v', 100), ('directPower', 'w', 1)):
            if k not in ix:
                continue
            acc = [[0.0, 0] for _ in range(n)]
            for r in rows:
                v, tt = r[ix[k]], r[ix['sumDuration']]
                if v is not None and tt is not None:
                    b = acc[int(tt // 10)]; b[0] += v * m; b[1] += 1
            arr = [rint(a / c) if c else None for a, c in acc]
            if any(x for x in arr):
                out[o] = arr
        return out or None
    except Exception:
        return None


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 10
    days = max(1, min(days, int(os.environ.get('MAX_DAYS', '60'))))
    today = dt.date.today()
    old = today - dt.timedelta(days=days)
    # the app stores MM-DD and assumes the current season year; never pull last year's December
    old = max(old, dt.date(2026, 1, 1))
    acts = api('activities', oldest=old, newest=today)
    acts = [a for a in acts if a.get('type') in SPORT and (a.get('moving_time') or 0) >= 480]
    ftp_last = next((a.get('icu_rolling_ftp') for a in sorted(acts, key=lambda a: a['start_date_local'], reverse=True) if a.get('icu_rolling_ftp')), None)
    acts += garmin_fill(old, today, {a['start_date_local'] for a in acts})
    acts.sort(key=lambda a: a['start_date_local'])

    # apparent temperature, Tel Aviv, one call for the whole window
    temps = {}
    if any(SPORT[a['type']] in 'RB' and not (a.get('trainer') or a['type'].startswith('Virtual')) for a in acts):
        # weather matters (heat changes HR and pace), so try hard, but never let it stop the sync:
        # forecast API, then the archive API (separate host and quota), 3 tries each with backoff.
        # A session that still gets no temperature is retried by the next run (empty fields never overwrite).
        w = None
        q = 'latitude=32.08&longitude=34.78&hourly=apparent_temperature&timezone=Asia%2FJerusalem'
        urls = ['https://api.open-meteo.com/v1/forecast?%s&past_days=%d&forecast_days=1' % (q, min(days + 1, 92)),
                'https://archive-api.open-meteo.com/v1/archive?%s&start_date=%s&end_date=%s' % (q, old, today)]
        for u in urls:
            for wait in (0, 8, 25):
                time.sleep(wait)
                try:
                    w = get(u, auth=False)
                except SystemExit:
                    w = None
                if w and (w.get('hourly') or {}).get('time'):
                    break
            if w and (w.get('hourly') or {}).get('time'):
                break
        h = (w or {}).get('hourly') or {}
        temps = {k: v for k, v in zip(h.get('time') or [], h.get('apparent_temperature') or []) if v is not None}
        # hourly cache, so a later run that can't reach the weather API never loses a known temperature
        cf = os.environ.get('TEMPS_CACHE') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '.temps.json')
        try:
            cache = json.load(open(cf))
        except Exception:
            cache = {}
        cache.update(temps); temps = cache
        cut = (today - dt.timedelta(days=120)).isoformat()
        try:
            json.dump({k: v for k, v in cache.items() if k >= cut}, open(cf, 'w'), separators=(',', ':'))
        except Exception:
            pass

    rows, seen, used, ride_end, laps, strm, kcal = [], set(), set(), None, {}, {}, {}
    for a in acts:
        sp = SPORT[a['type']]
        start = dt.datetime.fromisoformat(a['start_date_local'])
        key = (a['start_date_local'], a.get('moving_time'))
        if key in seen:
            continue
        seen.add(key)
        # session key = date, hour, sport. A second session of the sport in that hour gets "HH:MM", so it doesn't replace the first
        hh = start.strftime('%H')
        if (start.date(), hh, sp) in used:
            hh = start.strftime('%H:%M')
        used.add((start.date(), hh, sp))
        mins = rint((a.get('moving_time') or 0) / 60.0)
        virt = 1 if (a.get('trainer') or a['type'].startswith('Virtual')) else 0
        ef = dc = None
        d = {}
        if a.get('_g'):
            tok, gid = a['_g']
            if a.get('calories'):
                kcal[start.strftime('%m-%d ') + hh + '|' + sp] = int(a['calories'])
            s10 = garmin_streams(tok, gid, a.get('elapsed_time'))
            if s10:
                strm[start.strftime('%m-%d ') + hh + '|' + sp] = s10
                # EF and decoupling like Intervals: output (W, or m/min) per beat, first half vs second half
                h, o = s10.get('h') or [], (s10.get('w') if sp == 'B' else [v * 0.6 if v else v for v in s10.get('v') or []]) or []
                pr = [(x, y) for x, y in zip(o, h) if x and y]
                if len(pr) > 20:
                    ef = sum(x for x, _ in pr) / sum(y for _, y in pr)
                    if sp == 'B' and a.get('icu_weighted_avg_watts') and a.get('average_heartrate'):
                        ef = a['icu_weighted_avg_watts'] / a['average_heartrate']
                    m = len(pr) // 2
                    r1 = sum(x for x, _ in pr[:m]) / sum(y for _, y in pr[:m]); r2 = sum(x for x, _ in pr[m:]) / sum(y for _, y in pr[m:])
                    dc = (r1 - r2) / r1 * 100 if r1 else None
            if sp == 'B' and ftp_last:
                a['icu_rolling_ftp'] = ftp_last
        elif sp in 'RBS':
            # one session's details failing (after get()'s retries) leaves its detail fields empty; the next sync fills them
            try:
                d = api('activity/%s' % a['id'], root=True, intervals='true') or {}
            except SystemExit:
                d = {}
            ef, dc = d.get('icu_efficiency_factor'), d.get('decoupling')
            # laps / intervals: T sec,m,speed cm/s,hr,maxhr,cad,watts
            iv = [x for x in (d.get('icu_intervals') or []) if x.get('type') == 'WORK' or (x.get('elapsed_time') or 0) >= 30][:40]
            if iv:
              laps[start.strftime('%m-%d ') + hh + '|' + sp] = ';'.join(
                ('W' if x.get('type') == 'WORK' else 'R') + ','.join([
                    str(x.get('elapsed_time') or 0), str(rint(x.get('distance') or 0)), str(rint((x.get('average_speed') or 0) * 100)),
                    num(x.get('average_heartrate')) if x.get('average_heartrate') else '', num(x.get('max_heartrate')) if x.get('max_heartrate') else '',
                    str(rint(x['average_cadence'])) if x.get('average_cadence') else '', num(x.get('average_watts')) if x.get('average_watts') else ''])
                for x in iv)
            if (d.get('calories') or a.get('calories')):
                kcal[start.strftime('%m-%d ') + hh + '|' + sp] = int(d.get('calories') or a.get('calories'))
            s10 = streams10(a['id'])
            if s10:
                strm[start.strftime('%m-%d ') + hh + '|' + sp] = s10
            a = dict(a, **{k: v for k, v in d.items() if v is not None and a.get(k) is None})
        IF = a.get('icu_intensity')
        IF = IF / 100.0 if IF is not None else None
        z = a.get('icu_hr_zone_times')
        spd = a.get('average_speed') or 0
        # 22.12: a run's pace = moving time over distance, as the session window. average_speed counts standing rests in some runs
        # (21.12: 5:45 instead of 5:10)
        if sp == 'R' and a.get('moving_time') and a.get('distance'):
            spd = a['distance'] / a['moving_time']
        pace = ''
        if spd > 0 and sp == 'R':
            pace = str(rint(1000 / spd))
        elif spd > 0 and sp == 'S':
            pace = str(rint(100 / spd))
        tp = ''
        if sp in 'RB' and not virt:
            mid = start + dt.timedelta(seconds=(a.get('elapsed_time') or a.get('moving_time') or 0) / 2.0)
            mid = (mid + dt.timedelta(minutes=30)).replace(minute=0, second=0)
            t = temps.get(mid.strftime('%Y-%m-%dT%H:00'))
            tp = num(t, 1) if t is not None else ''
        km = (a.get('distance') or 0) / 1000.0
        f = [start.strftime('%Y-%m-%d ') + hh, sp, str(virt), cat(sp, a, mins, IF, z, ride_end), (a.get('name') or '').replace('|', '/'),
             str(mins), num(km, 1) if km else '', num(a.get('total_elevation_gain')) if sp in 'RB' else '',
             num(a.get('icu_training_load')), num(a.get('average_heartrate')), pace,
             num(a.get('icu_weighted_avg_watts')) if sp == 'B' else '', num(IF, 2) if IF is not None else '',
             num(ef, 2) if ef is not None else '', num(dc, 1) if dc is not None else '', tp,
             str(z12(z)) if z12(z) is not None else '', num(a.get('icu_rolling_ftp')) if sp == 'B' else '']
        rows.append('|'.join(f))
        if sp == 'B':
            ride_end = start + dt.timedelta(seconds=a.get('elapsed_time') or a.get('moving_time') or 0)

    well = []
    fix = {}  # manual sleep corrections: wellness comment contains "sleep fix" -> this sleep wins over Garmin
    for w in api('wellness', oldest=old, newest=today):
        wt = w.get('weight')
        sl = w.get('sleepSecs')
        if sl and 'sleep fix' in (w.get('comments') or '').lower():
            fix[w['id']] = {'sleepH': round(sl / 3600.0, 2)}
        well.append('|'.join([w['id'], num(w.get('ctl'), 1), num(w.get('atl'), 1), num(w.get('hrv')),
                              num(w.get('restingHR')), num(sl / 3600.0, 1) if sl else '', num(w.get('sleepScore')),
                              num(wt) if wt and wt >= 70 else '', num(w.get('vo2max'))]))
    print(json.dumps({'ok': True, 'acts': rows, 'well': ';'.join(well), 'laps': laps, 'streams': strm, 'kcal': kcal, 'fix': fix, 'from': str(old), 'to': str(today)},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
