<h1 align="center">ISRAMAN 113 - Training Dashboard</h1>

<p align="center">
  <b>UVU - "you vs you".</b><br>
  A self-updating training dashboard I built for my preparation for the Challenge ISRAMAN 113 triathlon
  (1.9 km swim, 90 km bike, 21.1 km run) in Eilat, January 2027.
</p>

<p align="center">
  <a href="https://jonathanshefer.github.io/israman-113/"><b>Open the live dashboard</b></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/GitHub_Actions-sync_every_30_min-2088FF?logo=githubactions&logoColor=white" alt="GitHub Actions">
  <img src="https://img.shields.io/badge/GitHub_Pages-hosted-222222?logo=github&logoColor=white" alt="GitHub Pages">
  <img src="https://img.shields.io/badge/data-Intervals.icu_+_Garmin-FC5200" alt="Data sources">
  <img src="https://img.shields.io/badge/PWA-installable-5A0FC8" alt="PWA">
</p>

![Overview: days to the race, readiness and weekly load](docs/overview.jpg)

## What it does

All my training data in one place, updated by itself, in the form I actually want to read it:

- **Overview** - days to the race, today's readiness, load and form trends.
- **Training calendar** - every swim, bike and run session by week, with intervals, pace, power and heart rate,
  and a weekly summary.
- **Analysis** - fitness / fatigue / form (CTL, ATL, TSB), efficiency factor, decoupling and comparisons
  between similar sessions.
- **Recovery** - daily recovery metrics next to the training load.
- **Installable** on a phone as a web app, with optional morning notifications.

The interface is in Hebrew.

![Training calendar](docs/training-calendar.jpg)

## How it works

```
Intervals.icu API ---+
                     +--> Python sync scripts --> JSON data --> static site --> GitHub Pages
Garmin API ----------+        (GitHub Actions, every 30 minutes)
```

- **Two data sources, one truth.** Sessions, laps and 10-second streams come from Intervals.icu; daily
  recovery data comes from Garmin. Each data item has one primary source and a defined fallback, with explicit
  de-duplication rules, documented in [SOURCES.md](SOURCES.md).
- **Scheduled pipeline.** A GitHub Actions workflow pulls both APIs, merges the results into JSON files,
  commits them and deploys the site. No server to run or pay for.
- **Static front end.** A single-page site with no framework and no backend; charts are drawn from the JSON.
- **Handles real-world data gaps.** For example, rides that arrive through Strava come back empty from the
  Intervals API, so the sync fills them from Garmin and computes the same metrics with the same method.
- **Tested.** The sync and notification logic have unit tests (`sync/test_*.py`).

## Repository layout

| Path | Content |
| --- | --- |
| `site/` | The static site that GitHub Pages serves (HTML, data JSON, icons, service worker) |
| `sync/` | Python scripts: Intervals and Garmin sync, site build, notifications, tests |
| `.github/workflows/sync.yml` | Scheduled sync and deploy |
| `SOURCES.md` | Data sources, fallbacks, de-duplication rules and pipeline notes |

## Setup (for a fork)

1. Add repository secrets under Settings > Secrets and variables > Actions:
   `INTERVALS_API_KEY`, `INTERVALS_ATHLETE_ID`, `GARMIN_API_KEY`.
2. Settings > Pages > Source: GitHub Actions.
3. Actions > sync-and-deploy > Run workflow (use `days=340` once for a full backfill).

No API keys are stored in the repository.

## How it was built

A personal project built with AI-assisted development (Claude Code). The site is a read-only, shareable copy of
a private coaching app I use daily; the private part (coach chat, notes, nutrition log) is not in this repository.

## Contact

Jonathan Shefer - Electrical Engineering student, Tel Aviv University

[jonathan.shefer@gmail.com](mailto:jonathan.shefer@gmail.com) |
[LinkedIn](https://www.linkedin.com/in/jonathan-shefer-5720033b9)
