"""Upload new GEOID bike-computer rides to Garmin Connect.

GEOID sends rides straight to Intervals.icu but not to Garmin. This takes each new GEOID ride
from Intervals (the original FIT), imports it into Garmin Connect (as an import, so Garmin does
not re-export it to Strava), and remembers what it sent.
Garmin then sends the ride back to Intervals as a second activity (source GARMIN_CONNECT); that copy
is deleted from Intervals so the load is not counted twice (approved by Jonathan 12.12.2026).

Runs on the Mac (launchd, every 30 min) with the venv ~/.venvs/garmin (garminconnect 0.3.x).
Garmin login: run sync/garmin_login.py once in a terminal; tokens stay in ~/.config/intervals/garminconnect.
Intervals key: ~/.config/intervals/.env. State: ~/.config/intervals/geoid_garmin.json.
"""
import base64, datetime as dt, gzip, json, os, sys, tempfile, time, urllib.error, urllib.request

CONF = os.path.expanduser('~/.config/intervals')
ENV = os.path.join(CONF, '.env')
STATE = os.path.join(CONF, 'geoid_garmin.json')
TOKENS = os.path.join(CONF, 'garminconnect')
ALERT = os.path.join(CONF, 'geoid_garmin_alert.json')  # {"alerted": bool, "checked": "YYYY-MM-DD"}
RIDES = {'Ride', 'VirtualRide', 'GravelRide', 'MountainBikeRide'}
DAYS = 14          # look-back window; older rides are left alone
MIN_SEC = 300      # skip empty test recordings


class Duplicate(Exception):
    """Garmin already has this activity."""


def pick(acts, done):
    return [a for a in acts if a.get('type') in RIDES and 'GEOID' in (a.get('device_name') or '')
            and a.get('source') != 'GARMIN_CONNECT'  # Garmin's own copy of a ride we uploaded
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


# ---- Garmin's copy: Garmin sends each uploaded ride back to Intervals as a second activity, which
# would count its load twice. Once the original is uploaded (in done), that copy is deleted from Intervals.
def copies(acts, done):
    """Garmin-sourced activities that are the same GEOID ride as an original we uploaded."""
    orig = [a for a in acts if a.get('id') in done and a.get('source') != 'GARMIN_CONNECT']
    def same(c, o):
        return (c.get('start_date_local') == o.get('start_date_local') and c.get('type') == o.get('type')
                and abs((c.get('distance') or 0) - (o.get('distance') or 0)) <= 0.01 * max(o.get('distance') or 0, 1))
    return [c for c in acts if c.get('source') == 'GARMIN_CONNECT' and 'GEOID' in (c.get('device_name') or '')
            and any(same(c, o) for o in orig)]


def remove_copies(acts, done, delete):
    """Delete each copy; a failure is retried next run. Returns how many were deleted."""
    n = 0
    for c in copies(acts, done):
        try:
            delete(c)
            n += 1
            print('deleted Garmin copy', c['id'], (c.get('start_date_local') or '')[:16])
        except Exception as e:
            print('delete failed', c.get('id'), type(e).__name__, str(e)[:200], file=sys.stderr)
    return n


# ---- login alert: one iPhone push per failure streak, login checked at least once a day ----
LOGIN_MSG = {'title': 'Garmin: צריך להתחבר שוב',
             'body': 'רכיבות GEOID לא עולות ל-Garmin. במחשב: ~/.venvs/garmin/bin/python ~/Developer/israman-app/sync/garmin_login.py'}


def _load(p):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return {}


def _save(p, d):
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f)
    os.replace(tmp, p)


def is_auth_error(e):
    return 'Authentication' in type(e).__name__


def login_alert(ok, path, send):
    """ok=False sends LOGIN_MSG once until a later ok=True; a failed send is retried next run."""
    st = _load(path)
    if ok:
        if st.pop('alerted', None):
            _save(path, st)
        return
    if st.get('alerted'):
        return
    try:
        send(dict(LOGIN_MSG))
    except Exception as e:
        print('alert failed', type(e).__name__, file=sys.stderr)
        return
    st['alerted'] = True
    _save(path, st)
    print('login alert sent')


def check_due(path, today):
    return _load(path).get('checked') != today


def mark_checked(path, today):
    st = _load(path)
    st['checked'] = today
    _save(path, st)


def push(m):
    """Send m through the site's Web Push (same channel as the morning push), from local secrets."""
    vap = {}
    for line in open(os.path.join(CONF, 'vapid.env')):
        if '=' in line:
            k, v = line.strip().split('=', 1)
            vap[k] = v.strip().strip('"\'')
    os.environ['VAPID_PRIVATE'] = vap['VAPID_PRIVATE']
    os.environ['WEBPUSH_SUB'] = open(os.path.join(CONF, 'webpush_sub.json')).read()
    os.environ.pop('NTFY_TOPIC', None)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import morning_notify as M
    if not M.deliver(m, M.senders()):
        raise RuntimeError('push not delivered')


# ---- Intervals and Garmin ----
def env():
    c = {}
    for line in open(ENV):
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.strip().split('=', 1)
            c[k] = v.strip().strip('"\'')
    return c


def intervals(c, path, raw=False, method='GET'):
    h = {'User-Agent': 'israman-sync/1.0', 'Accept': 'application/json',
         'Authorization': 'Basic ' + base64.b64encode(('API_KEY:' + c['INTERVALS_API_KEY']).encode()).decode()}
    b = urllib.request.urlopen(urllib.request.Request('https://intervals.icu/api/v1/' + path, headers=h, method=method), timeout=90).read()
    return b if raw or method != 'GET' else json.loads(b)


def when_online(call, sleep=time.sleep, waits=(10, 20, 40, 80, 150)):
    """Right after a boot or wake the job can start before the Wi-Fi: wait up to 5 min instead of dropping the run."""
    for w in waits:
        try:
            return call()
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            sleep(w)
    return call()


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
    try:
        acts = when_online(lambda: intervals(c, 'athlete/%s/activities?oldest=%s' % (c['INTERVALS_ATHLETE_ID'], oldest)))
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, OSError) as e:
        print('no network, next run in 30 min:', str(e)[:100], file=sys.stderr)
        return
    done = load_done()
    remove_copies(acts, done, lambda a: intervals(c, 'activity/%s' % a['id'], method='DELETE'))
    today = dt.date.today().isoformat()
    waiting = pick(acts, done)
    if not waiting and not check_due(ALERT, today):
        print('no new GEOID rides')
        return
    try:
        upload = garmin_uploader()
    except Exception as e:
        if not is_auth_error(e):
            raise  # network etc.: retried next run, no alert
        print('garmin login failed:', str(e)[:200], file=sys.stderr)
        login_alert(False, ALERT, push)
        return
    login_alert(True, ALERT, push)
    mark_checked(ALERT, today)
    if not waiting:
        print('no new GEOID rides (login ok)')
        return
    n = run(acts, done, lambda a: intervals(c, 'activity/%s/file' % a['id'], raw=True), upload)
    print('done,', n, 'uploaded')


if __name__ == '__main__':
    main()
