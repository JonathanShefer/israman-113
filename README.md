# ISRAMAN 113 - shareable training site

Read-only copy of the coach app (claude.ai artifact). Updated every 30 minutes by GitHub Actions
from Intervals.icu (sessions, laps, streams, calories, wellness) and the Garmin Personal API
(daily calories, sleep stages, HRV, Body Battery, stress). Sources and dedup rules: SOURCES.md.

Secrets (Settings > Secrets and variables > Actions): INTERVALS_API_KEY, INTERVALS_ATHLETE_ID, GARMIN_API_KEY.
Pages: Settings > Pages > Source: GitHub Actions.
Manual run: Actions > sync-and-deploy > Run workflow (days=340 once for a full backfill).

The private app (coach chat, notes, nutrition log) stays in claude.ai; this site does not touch it.
