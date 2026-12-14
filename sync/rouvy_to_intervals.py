"""Upload ROUVY rides from Garmin Connect to Intervals.icu (runs in GitHub Actions, no Mac needed).

ROUVY sends rides to Garmin Connect only. Garmin does not pass rides from other apps on to Intervals,
and the Strava route is gone (Strava is disconnected from Intervals, and its rides came back empty
anyway). So since 2026-11-28 ROUVY rides were missing in Intervals, and CTL/ATL/TSB undercounted them.

Each run: virtual rides in Garmin from the last DAYS days that have no Intervals activity within
3 minutes of their start -> download the original FIT from Garmin -> upload it to Intervals.
Once uploaded, the ride is in Intervals and the next run skips it. Never fails the workflow.
Usage: python sync/rouvy_to_intervals.py [--dry]
"""
import base64, datetime as dt, io, json, os, sys, urllib.parse, urllib.request, uuid, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
VIRTUAL = {'virtual_ride', 'indoor_cycling'}
DAYS = int(os.environ.get('ROUVY_DAYS', '21'))
TOL = 180  # seconds between Garmin and Intervals start times that still count as the same ride


def ts(s):
    try:
        return dt.datetime.fromisoformat((s or '').replace(' ', 'T')[:19])
    except ValueError:
        return None


def pick(garmin, acts):
    """Garmin virtual rides (8 min+) that Intervals does not have yet."""
    have = [t for t in (ts(a.get('start_date_local')) for a in acts) if t]
    out = []
    for g in garmin:
        t = ts(g.get('startTimeLocal'))
        if (g.get('activityType') or {}).get('typeKey') not in VIRTUAL or not t or (g.get('duration') or 0) < 480:
            continue
        if not any(abs((t - h).total_seconds()) <= TOL for h in have):
            out.append(g)
    return out


def fit_from(b):
    """Garmin sends the original file as a zip; return (filename, FIT bytes)."""
    if b[:2] == b'PK':
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            n = next(x for x in z.namelist() if x.lower().endswith('.fit'))
            return n, z.read(n)
    return 'activity.fit', b


def multipart(filename, data):
    k = uuid.uuid4().hex
    body = ('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n' % (k, filename)).encode() + data + ('\r\n--%s--\r\n' % k).encode()
    return body, 'multipart/form-data; boundary=' + k


def run(todo, acts, fetch, upload):
    n = 0
    for g in todo:
        try:
            name, data = fetch(g)
            upload(name, data, g)
            n += 1
            print('uploaded', g.get('startTimeLocal'), g.get('activityName'))
        except Exception as e:
            print('failed', g.get('startTimeLocal'), type(e).__name__, str(e)[:150])
    return n


def conf():
    """Intervals key from the environment (GitHub secrets) or ~/.config/intervals/.env (Mac)."""
    if os.environ.get('INTERVALS_API_KEY') and os.environ.get('INTERVALS_ATHLETE_ID'):
        return {k: os.environ[k] for k in ('INTERVALS_API_KEY', 'INTERVALS_ATHLETE_ID')}
    c = {}
    for line in open(os.path.expanduser('~/.config/intervals/.env')):
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.strip().split('=', 1)
            c[k] = v.strip().strip('"\'')
    return c


def main():
    import garmin_sync as G
    dry = '--dry' in sys.argv
    c = conf()
    today = dt.date.today()
    old = (today - dt.timedelta(days=DAYS)).isoformat()
    auth = {'User-Agent': 'israman-sync/1.0',
            'Authorization': 'Basic ' + base64.b64encode(('API_KEY:' + c['INTERVALS_API_KEY']).encode()).decode()}
    base = 'https://intervals.icu/api/v1/athlete/%s/activities' % c['INTERVALS_ATHLETE_ID']
    acts = json.load(urllib.request.urlopen(urllib.request.Request(
        base + '?oldest=%s&newest=%s' % (old, today.isoformat()), headers=dict(auth, Accept='application/json')), timeout=90))
    tok = G.token()
    garmin = G.get(tok, '/activitylist-service/activities/search/activities?startDate=%s&endDate=%s&limit=200'
                   % (old, today.isoformat())) or []
    todo = pick(garmin, acts)
    if not todo:
        print('rouvy: nothing missing')
        return
    if dry:
        for g in todo:
            print('would upload', g.get('startTimeLocal'), g.get('activityName'))
        return

    def fetch(g):
        r = urllib.request.Request(G.B + '/download-service/files/activity/%s' % g['activityId'],
                                   headers=dict(G.H, Authorization='Bearer ' + tok))
        return fit_from(urllib.request.urlopen(r, timeout=90).read())

    def upload(name, data, g):
        body, ctype = multipart(name, data)
        q = urllib.parse.urlencode({'name': g.get('activityName') or 'ROUVY', 'external_id': 'garmin_%s' % g['activityId']})
        urllib.request.urlopen(urllib.request.Request(base + '?' + q, data=body, method='POST',
                                                      headers=dict(auth, **{'Content-Type': ctype})), timeout=120).read()
    print('rouvy: %d uploaded of %d' % (run(todo, acts, fetch, upload), len(todo)))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # never break the site sync
        print('rouvy: skipped,', type(e).__name__, str(e)[:200])
