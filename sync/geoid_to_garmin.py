"""Upload new GEOID bike-computer rides to Garmin Connect.

GEOID sends rides straight to Intervals.icu but not to Garmin. This takes each new GEOID ride
from Intervals (the original FIT), imports it into Garmin Connect (as an import, so Garmin does
not re-export it to Strava), and remembers what it sent.

Runs on the Mac (launchd, every 30 min) with the venv ~/.venvs/garmin (garminconnect 0.3.x).
Garmin login: run sync/garmin_login.py once in a terminal; tokens stay in ~/.config/intervals/garminconnect.
Intervals key: ~/.config/intervals/.env. State: ~/.config/intervals/geoid_garmin.json.
"""
import base64, datetime as dt, gzip, json, os, sys, tempfile, urllib.request

CONF = os.path.expanduser('~/.config/intervals')
ENV = os.path.join(CONF, '.env')
STATE = os.path.join(CONF, 'geoid_garmin.json')
TOKENS = os.path.join(CONF, 'garminconnect')
RIDES = {'Ride', 'VirtualRide', 'GravelRide', 'MountainBikeRide'}
DAYS = 14          # look-back window; older rides are left alone
MIN_SEC = 300      # skip empty test recordings


class Duplicate(Exception):
    """Garmin already has this activity."""


def pick(acts, done):
    return [a for a in acts if a.get('type') in RIDES and 'GEOID' in (a.get('device_name') or '')
            and (a.get('moving_time') or 0) >= MIN_SEC and a.get('id') not in done]


def fit_bytes(b):
    if b[:2] == b'\x1f\x8b':
        b = gzip.decompress(b)
    if b[8:12] != b'.FIT':
        raise ValueError('not a FIT file')
    return b


def load_done(p=STATE):
    try:
        return set(json.load(open(p)).get('done', []))
    except (OSError, ValueError):
        return set()


def save_done(p, done):
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump({'done': sorted(done)}, f)
    os.replace(tmp, p)


def run(acts, done, fetch, upload, state=STATE):
    """Upload each new ride; a ride is marked done after success or a duplicate answer. Returns uploads."""
    n = 0
    for a in pick(acts, done):
        try:
            data = fit_bytes(fetch(a))
            with tempfile.NamedTemporaryFile(suffix='.fit', delete=False) as f:
                f.write(data)
            try:
                upload(f.name, a)
                n += 1
                print('uploaded', a['id'], a.get('start_date_local', '')[:16])
            except Duplicate:
                print('already in Garmin', a['id'])
            finally:
                os.unlink(f.name)
            done.add(a['id'])
            save_done(state, done)
        except Exception as e:  # keep going; it is retried next run
            print('failed', a.get('id'), type(e).__name__, str(e)[:200], file=sys.stderr)
    return n


# ---- Intervals and Garmin ----
def env():
    c = {}
    for line in open(ENV):
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.strip().split('=', 1)
            c[k] = v.strip().strip('"\'')
    return c


def intervals(c, path, raw=False):
    h = {'User-Agent': 'israman-sync/1.0', 'Accept': 'application/json',
         'Authorization': 'Basic ' + base64.b64encode(('API_KEY:' + c['INTERVALS_API_KEY']).encode()).decode()}
    b = urllib.request.urlopen(urllib.request.Request('https://intervals.icu/api/v1/' + path, headers=h), timeout=90).read()
    return b if raw else json.loads(b)


def garmin_uploader():
    from garminconnect import Garmin
    g = Garmin()
    g.login(TOKENS)

    def upload(path, act):
        try:
            g.import_activity(path)
        except Exception as e:
            s = str(e).lower()
            if '409' in s or 'duplicate' in s or 'already exists' in s:
                raise Duplicate() from e
            raise
    return upload


def main():
    c = env()
    oldest = (dt.date.today() - dt.timedelta(days=DAYS)).isoformat()
    acts = intervals(c, 'athlete/%s/activities?oldest=%s' % (c['INTERVALS_ATHLETE_ID'], oldest))
    done = load_done()
    if not pick(acts, done):
        print('no new GEOID rides')
        return
    n = run(acts, done, lambda a: intervals(c, 'activity/%s/file' % a['id'], raw=True), garmin_uploader())
    print('done,', n, 'uploaded')


if __name__ == '__main__':
    main()
