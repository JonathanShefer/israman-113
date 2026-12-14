# Data sources and update pipeline (updated 2026-12-05)

Applies to both: the shareable site (GitHub repo israman-113) and the private coach app (claude.ai artifact, Mac copy ~/Developer/israman-app). Both run the same scripts: sync/intervals_sync.py and sync/garmin_sync.py.

## What comes from where - one source per item, no duplicates

| Data | Primary | Fallback | Notes |
|---|---|---|---|
| Session list (type, time, distance, pace, HR, power, NP, IF, load) | Intervals API | Garmin Connect activities | Fallback only for sessions Intervals returns empty or not at all (see "Strava gap") |
| Laps / reps | Intervals (icu_intervals) | none | Garmin-filled sessions have no laps (ROUVY rides are one lap anyway); the app finds reps from the 10s streams |
| 10s streams (HR, speed, power) for charts and comparisons | Intervals streams | Garmin activity details | |
| EF, decoupling | Intervals | computed from the Garmin streams, same method (NP/HR for bike; m/min per beat for run; first half vs second half) | |
| eFTP (rolling) | Intervals | last known Intervals value | |
| Calories per session | Intervals | Garmin | |
| Fitness, fatigue, form (CTL, ATL, TSB) | Intervals wellness (daily) | none | Daily values, independent of the session rows. Intervals includes Strava-imported rides in them even when the API hides the ride itself |
| Strength sessions | Intervals if recorded, else imputed Tue/Fri at 350 kcal | | coach/main skipStr removes a day that did not happen |
| Day calories (total, active, resting) | Garmin daily summary | 2,250 + sessions | Never add session calories on top, except imputed strength. Today (partial) uses the estimate |
| Sleep + stages, HRV, resting HR, steps, stress, Body Battery, weight, VO2max | Garmin | Intervals | |

## The Strava gap (found 2026-12-05)
- Since 2026-11-28 ROUVY rides reach Intervals only through Strava. Strava's API terms make Intervals return them empty (type/name/time null). The Intervals web page still shows them, so a browser read sees them and an API read does not.
- Fix in code: intervals_sync.py garmin_fill() lists Garmin Connect activities in the same window and adds every session whose start minute has no real Intervals row. Rows are built in the same format; streams come from Garmin details.
- Optional fix at the source: Intervals settings, Strava section, turn off activity import, so ROUVY uploads directly again (as until 2026-11-26).
- 2026-12-14: Strava is no longer connected to Intervals, so those rides were not in Intervals at all and CTL/ATL missed them (today CTL 59.4 -> 67.5 after the fix). Fix: sync/rouvy_to_intervals.py runs first in GitHub Actions. Every Garmin virtual ride (8 min+) with no Intervals activity within 3 min is downloaded as the original FIT from the Garmin Personal API and uploaded to Intervals (external_id garmin_<id>). The 7 rides from 28.11-10.12 were uploaded on 2026-12-14. garmin_fill() stays as a fallback. Tests: sync/test_rouvy.py.

## Dates
- Rows are keyed "MM-DD HH|sport" without a year; the apps assume 2026. intervals_sync.py never pulls before 2026-01-01, and site build.py drops any row dated after today (leftover December 2025 rows had shown up as 25-31.12).
- Open item: before 2027-01-01 both apps need a year in their keys, or January 2027 rows will be read as January 2026.

## Dedup rules
- Session key "MM-DD HH|sport". A key appears once; later inc docs overwrite earlier ones (empty fields keep the old value).
- Garmin fill skips any Garmin activity whose start minute matches an Intervals session.
- Daily key "YYYY-MM-DD": take Garmin if present, else Intervals. Never sum the two.

## Update pipeline

### Shareable site (https://jonathanshefer.github.io/israman-113/)
- GitHub Actions workflow .github/workflows/sync.yml, job "sync": runs sync/build.py, which runs both scripts and merges into site/data.json, streams.json, kcal.json, garmin.json, status.json; commits them and deploys Pages.
- Schedule: GitHub cron (:11 and :41) did not fire on this repo, so job "next" sleeps 26 min and dispatches the next run. Only the newest active run dispatches, so cron and chain never multiply. If the chain ever stops, the cron restarts it, or run it manually: Actions > sync-and-deploy > Run workflow.
- Secrets: INTERVALS_API_KEY, INTERVALS_ATHLETE_ID, GARMIN_API_KEY (entered by Jonathan).
- Default window: 10 days of sessions, 3 days of Garmin daily data; at 01 UTC 45 days.

### Private app (claude.ai artifact)
- On open (at most every 2h) and with the sync button: liveSync runs on the Mac: python3 sync/intervals_sync.py 10 and sync/garmin_sync.py 3 in ~/Developer/israman-app, then writes the db (inc, laps, kcal, streams, garmin/live). Same scripts as the site, so the same Garmin fill.
- Backup when the Mac is closed: scheduled task 09:00/22:00 reads Intervals in Chrome (the web view does show Strava rides) and writes inc/laps/coach.

## How to check it works
1. Site: https://jonathanshefer.github.io/israman-113/status.json: "at" should be under ~35 min old; intervals and garmin both [true, null].
2. Runs: https://github.com/JonathanShefer/israman-113/actions: a run about every 30 min; each run's "next" job ends with "next run dispatched" (or "a newer run is active").
3. Data: the newest session in data.json (cols.inc doc "gh", acts) should match the latest workout in Garmin Connect.
4. A workout missing from both: check Garmin Connect first (did the watch/app upload?), then Intervals source (activity "source" field: STRAVA means empty via API, filled from Garmin).
5. App: the sync button reports the session count; if it fails, run the two scripts on the Mac by hand and read the JSON "error".

## Manual sleep fixes (added 2026-12-06)
- When the watch gets a night wrong, Jonathan tells Claude or the coach chat ("I slept 6.5"). The fix lives in two places that always agree:
  - Intervals.icu wellness for that day: sleepSecs = the real value, comment contains "sleep fix", day locked (so Garmin does not overwrite it).
  - App db doc fix/main {sleep:{YYYY-MM-DD:hours}, pending:{...}}; on the site, data.json docs["fix/main"].
- A fixed day beats Garmin's sleep everywhere (KPIs, charts, 7-day average, coach context). Sleep stages for that night are hidden.
- Flow: coach tool set_sleep writes fix/main and, from the Mac app, pushes to Intervals at once (otherwise at the next Mac sync, pending). intervals_sync.py reports days with the "sleep fix" comment as "fix"; build.py copies them into data.json, and the app's liveSync into fix/main. So a fix made on either side reaches the other within one sync.
- Mac sync button: /usr/bin/python3 has LibreSSL 2.8.3, Garmin TLS fails, garmin_fill() returns [] silently, so ROUVY rides were missing. The app now runs Homebrew python3 when present (2026-12-11). GitHub Actions is unaffected.
