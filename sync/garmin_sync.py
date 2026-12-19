"""Daily data from the Garmin Connect Personal API (see sync/SOURCES.md).
Usage: garmin_sync.py [days=3]  -> prints JSON {"ok":true,"d":{"YYYY-MM-DD":{...}}}
Key: ~/.config/intervals/garmin.env (GARMIN_API_KEY=...), saved by Jonathan. Never printed."""
import datetime as dt, json, os, sys, urllib.request
ENV = os.path.expanduser(os.environ.get('GARMIN_ENV', '~/.config/intervals/garmin.env'))
B = 'https://personal.connectapi.garmin.com'
H = {'User-Agent': 'israman-sync/1.0'}
def fail(m):
    print(json.dumps({'ok': False, 'error': m})); sys.exit(1)
def token():
    try:
        k = os.environ.get('GARMIN_API_KEY') or [l.split('=', 1)[1].strip() for l in open(ENV) if l.startswith('GARMIN_API_KEY=')][0]
    except Exception:
        fail('missing GARMIN_API_KEY in ' + ENV)
    try:
        r = urllib.request.Request(B + '/personalapitoken-service/personal-api/personal-api-key/token', data=b'', method='POST', headers=dict(H, Authorization='ApiKey ' + k))
        return urllib.request.urlopen(r, timeout=30).read().decode().strip()
    except Exception as e:
        fail('token: %s' % e)
def get(tok, p):
    try:
        r = urllib.request.Request(B + p, headers=dict(H, Authorization='Bearer ' + tok, Accept='application/json'))
        b = urllib.request.urlopen(r, timeout=30).read()
        return json.loads(b) if b else None
    except Exception:
        return None
def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 3
    days = max(1, min(days, 370))
    tok = token(); today = dt.date.today(); D = {}
    for i in range(days):
        d = (today - dt.timedelta(days=i)).isoformat(); o = {}
        u = get(tok, '/usersummary-service/usersummary/daily?calendarDate=' + d) or {}
        for src, dst in (('totalKilocalories', 'tot'), ('activeKilocalories', 'act'), ('bmrKilocalories', 'bmr'), ('totalSteps', 'steps'), ('restingHeartRate', 'rhr'),
                         ('averageStressLevel', 'stress'), ('bodyBatteryHighestValue', 'bbHi'), ('bodyBatteryLowestValue', 'bbLo'), ('bodyBatteryChargedValue', 'bbCh'),
                         ('bodyBatteryDrainedValue', 'bbDr'), ('moderateIntensityMinutes', 'imMod'), ('vigorousIntensityMinutes', 'imVig')):
            if u.get(src) is not None:
                o[dst] = round(u[src]) if isinstance(u[src], float) else u[src]
        s = get(tok, '/sleep-service/sleep/dailySleep?date=' + d) or {}
        if s.get('sleepTimeSeconds'):
            o['sleepH'] = round(s['sleepTimeSeconds'] / 3600, 2)
            for src, dst in (('deepSleepSeconds', 'deep'), ('remSleepSeconds', 'rem'), ('lightSleepSeconds', 'light'), ('awakeSleepSeconds', 'awake')):
                if s.get(src) is not None:
                    o[dst] = round(s[src] / 60)
            sc = ((s.get('sleepScores') or {}).get('overall') or {}).get('value')
            if sc is not None:
                o['sleepScore'] = sc
        if s.get('napTimeSeconds'):  # daytime naps, on the day they happened (Intervals adds them to the next night)
            o['nap'] = round(s['napTimeSeconds'] / 60)
        if o:
            o['today'] = d == today.isoformat()
            D[d] = o
    hv = get(tok, '/hrv-service/hrv/daily/%s/%s' % ((today - dt.timedelta(days=days - 1)).isoformat(), today.isoformat())) or {}
    for h in hv.get('hrvSummaries') or []:
        x = D.setdefault(h['calendarDate'], {})
        x.update({k2: h.get(k1) for k1, k2 in (('lastNightAvg', 'hrv'), ('weeklyAvg', 'hrv7'), ('status', 'hrvStatus')) if h.get(k1) is not None})
    print(json.dumps({'ok': True, 'd': D}, separators=(',', ':')))
if __name__ == '__main__':
    main()
