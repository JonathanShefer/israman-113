# Data sources - one source per item, no duplicates (decided 2026-12-05)

| Data | Source | Notes |
|---|---|---|
| Sessions (list, type, time, distance, pace, HR, power) | Intervals | Garmin activities are NOT imported - avoids duplicates |
| Laps, 10s streams (charts and comparisons) | Intervals | |
| Load and fitness: CTL, ATL, TSB, eFTP, EF, decoupling, zones | Intervals | Its calculations are better than Garmin's |
| Calories per session | Intervals | Same number Garmin writes into the FIT file |
| Strength sessions | Intervals if recorded (WeightTraining), else imputed Tue/Fri at 350 kcal | C.skipStr removes a day that did not happen |
| Total calories per day (total, active, resting) | Garmin (sync/garmin_sync.py, db garmin/*, v1/garmin.json) | Already includes recorded workouts - never add session calories on top, except imputed strength (not on the watch). Today (partial) uses the estimate. Fallback: 2,250 + sessions |
| Steps, intensity minutes, stress, Body Battery | Garmin | |
| Sleep (duration, score, stages) | Garmin | Intervals sleep only as fallback |
| Overnight HRV, HRV status/baseline, resting HR | Garmin | Intervals values only as fallback (they come from Garmin anyway) |
| Weight, VO2max | Garmin | Fallback Intervals |

Dedup rules:
- Session key = "MM-DD HH|sport" from Intervals start_date_local. A key appears once; later inc docs overwrite earlier ones.
- Daily key = "YYYY-MM-DD". For each field take Garmin if present, else Intervals. Never sum the two.
- Day calories = Garmin total when present; otherwise base + sessions.
- Garmin Personal API key lives only on the Mac (~/.config/intervals/garmin.env), created and saved by Jonathan himself.
