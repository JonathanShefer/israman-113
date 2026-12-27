<h1 align="center">ISRAMAN 113 - Training Dashboard</h1>

<p align="center">
  <b>UVU - "you vs you".</b><br>
  A self-updating training dashboard I built for my preparation for the Challenge ISRAMAN 113 triathlon
  (1.9 km swim, 90 km bike, 21.1 km run) in Eilat, 29 January 2027.
</p>

<p align="center">
  <a href="https://jonathanshefer.github.io/israman-113/"><b>Open the live dashboard</b></a> |
  <a href="SOURCES.md">Data sources</a> |
  <a href="docs/METHODS.md">Methods and research</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/GitHub_Actions-sync_every_30_min-2088FF?logo=githubactions&logoColor=white" alt="GitHub Actions">
  <img src="https://img.shields.io/badge/GitHub_Pages-hosted-222222?logo=github&logoColor=white" alt="GitHub Pages">
  <img src="https://img.shields.io/badge/data-Intervals.icu_+_Garmin-FC5200" alt="Data sources">
  <img src="https://img.shields.io/badge/PWA-installable-5A0FC8" alt="PWA">
</p>

![Overview: days to the race, readiness, HRV, sleep and resting heart rate, each on its usual range](docs/overview.jpg)

## What it does

- **Overview** - days to the race, today's readiness score with its reasons, and eight tiles that place today's
  value on my usual range.
- **Analysis** - fitness, fatigue and form (CTL, ATL, TSB), training volume, intensity split and efficiency over time.
- **Training calendar** - every swim, bike and run by week, with the structure of each session and a weekly summary.
- **Session window** - power or pace, heart rate, cadence and elevation on one time axis, with detected intervals
  and climbs, thresholds, and a comparison with similar sessions. Key sessions also have a full written report.
- **Recovery** - HRV, resting heart rate and sleep next to the training load.
- **Phone** - installs as a web app, with a readiness notification in the morning and a summary after each workout.

It reports how ready the body is and what a session showed. It does not prescribe workouts; my coach does that.
The interface is in Hebrew.

![Session window: a long climbing ride with detected climbs, power, heart rate, cadence and elevation](docs/session-analysis.jpg)

![Training calendar: one card per session, one summary per week](docs/training-calendar.jpg)

## How it works

```mermaid
flowchart LR
  subgraph SRC[Sources]
    IV[Intervals.icu API]
    GA[Garmin API]
    OM[Open-Meteo]
  end
  subgraph GH[GitHub Actions, about every 30 min]
    RV[rouvy_to_intervals.py]
    BU[build.py]
    NO[morning_notify.py<br>post_notify.py<br>watch_json.py]
  end
  subgraph MAC[My Mac, every 30 min]
    GE[geoid_to_garmin.py]
    EN[Analysis engine]
  end
  GA --> RV --> IV
  IV --> BU
  GA --> BU
  OM --> BU
  BU --> DATA[(site/*.json)]
  DATA --> NO
  IV --> GE --> GA
  IV --> EN --> ENG[(site/eng, site/analysis)]
  DATA --> WEB[Dashboard on GitHub Pages]
  ENG --> WEB
  NO --> PH[Phone notifications, watch face data]
```

1. **Collect.** GitHub Actions first copies indoor ROUVY rides from Garmin to Intervals.icu, where they would
   otherwise be missing. It then pulls sessions, laps and streams from Intervals.icu, daily recovery data from Garmin
   and temperatures from Open-Meteo.
2. **Merge.** `build.py` writes one set of JSON files. Every item has one primary source and a defined fallback,
   so a session or a calorie total is never counted twice.
3. **Analyse.** The analysis engine runs on my Mac. It cleans each session, finds the intervals and climbs, computes
   what Intervals.icu does not provide, and pushes the results to `site/eng/` and `site/analysis/`.
4. **Publish.** GitHub Pages serves a single HTML page that draws everything from the JSON. There is no server and
   no front-end framework.
5. **Notify.** The same run sends the phone notifications and writes the small file the watch face reads.

## Where the data comes from

| Data | Source |
| --- | --- |
| Sessions, laps, 10-second streams, power, pace, load, CTL / ATL / TSB, eFTP | Intervals.icu |
| Sleep, HRV, resting heart rate, stress, Body Battery, steps, day calories, weight | Garmin, then Intervals.icu |
| Indoor rides | ROUVY, through Garmin |
| Outdoor rides | GEOID bike computer, through Intervals.icu |
| Feels-like temperature | Open-Meteo |
| Intervals, climbs, steady-state drift, run form, threshold confidence | Analysis engine, from the Intervals.icu streams |

Fallbacks, de-duplication rules and known gaps: [SOURCES.md](SOURCES.md).

## What the numbers are based on

Where Intervals.icu already has a number, the dashboard shows that number. The engine computes only what is missing.
Each constant in it is graded: taken from a published source, a common tool default, or tuned on my own data.
The claims that feed a calculation were checked against the original paper or source code.

The full list, with links and with what is deliberately not computed: [docs/METHODS.md](docs/METHODS.md).

## Where everything is

| Path | Content |
| --- | --- |
| [`SOURCES.md`](SOURCES.md) | Source, fallback and de-duplication rule for every data item, and how to check the sync |
| [`docs/METHODS.md`](docs/METHODS.md) | Readiness score, analysis methods, race estimate, research references |
| [`.github/workflows/sync.yml`](.github/workflows/sync.yml) | The scheduled sync and deploy |
| [`sync/build.py`](sync/build.py) | Runs the two pulls and merges them into `site/*.json` |
| [`sync/intervals_sync.py`](sync/intervals_sync.py), [`garmin_sync.py`](sync/garmin_sync.py) | Pull from each API |
| [`sync/rouvy_to_intervals.py`](sync/rouvy_to_intervals.py), [`geoid_to_garmin.py`](sync/geoid_to_garmin.py) | Move rides to the platform that is missing them |
| [`sync/morning_notify.py`](sync/morning_notify.py), [`post_notify.py`](sync/post_notify.py), [`watch_json.py`](sync/watch_json.py) | Morning readiness, workout summary, watch face data |
| [`sync/make_site_html.py`](sync/make_site_html.py) | Builds `site/index.html` from the private app, so the two stay the same |
| `sync/test_*.py` | Tests for the sync and notification logic |
| `site/index.html` | The dashboard (generated, not edited by hand) |
| `site/data.json`, `streams.json`, `garmin.json`, `kcal.json`, `temps.json` | Merged data |
| `site/eng/` | Engine output: one file per session, one per month, one for thresholds |
| `site/analysis/` | Written reports of key sessions, with charts |
| [`site/status.json`](site/status.json) | Time and result of the last sync |

The source of the analysis engine and of the watch face is not published. Only their output is here.

## Tests

Each test file runs on its own, without network access or keys:

```bash
for t in sync/test_*.py; do python3 "$t" || echo "FAILED $t"; done
```

## Setup (for a fork)

1. Add repository secrets under Settings > Secrets and variables > Actions:
   `INTERVALS_API_KEY`, `INTERVALS_ATHLETE_ID`, `GARMIN_API_KEY`.
   For notifications, also `WEBPUSH_SUB` and `VAPID_PRIVATE`.
2. Settings > Pages > Source: GitHub Actions.
3. Actions > sync-and-deploy > Run workflow (use `days=340` once for a full backfill).

A fork gets the sync and the dashboard. The session panels in `site/eng/` need the engine, which is not included.

## Privacy

API keys are stored as GitHub secrets and local files, never in the repository. Everything under `site/` is public,
including my training and recovery data and the coach texts shown on the dashboard.

## How it was built

A personal project built with AI-assisted development (Claude Code). The site is a read-only copy of a private
coaching app I use daily. The cover photo is from Unsplash.

## Contact

Jonathan Shefer - Electrical Engineering student, Tel Aviv University

[jonathan.shefer@gmail.com](mailto:jonathan.shefer@gmail.com) |
[LinkedIn](https://www.linkedin.com/in/jonathan-shefer-5720033b9)
