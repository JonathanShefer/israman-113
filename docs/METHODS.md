# Methods and research

How the numbers on the dashboard are produced, and what each one rests on. Where the data itself comes from is in
[SOURCES.md](../SOURCES.md).

## Rules

- **No recomputing.** If Intervals.icu has the number (moving time, normalized power, load, CTL / ATL / TSB, eFTP,
  decoupling, zone times), that number is shown as is.
- **Every constant is graded:** *sourced* (a published paper), *convention* (a tool default or coaching rule, not
  validated), or *tuned* (set on my own data).
- **Like with like.** Indoor and outdoor rides are never mixed, and hot and cool sessions are compared with a note.
- **Pauses are gaps,** never zero watts or zero heart rate.
- **No workout suggestions.** The dashboard describes; the coach decides.

## Readiness score

Starts at 100 and loses points for each sign of fatigue. The app, the morning notification and the watch face use the
same rules (`sync/morning_notify.py`).

| Input | Compared with |
| --- | --- |
| HRV, last night and 7-day average | The 60 days before the current week, plus or minus half a standard deviation |
| Resting heart rate | The same 60-day baseline; 5 bpm above it on two days is a flag |
| Sleep | Hours, sleep score, and short nights in a row |
| Body Battery | Garmin's daily high |
| Training load | TSB below -30, acute to chronic ratio above 1.3 and 1.5 |

Each flag also caps the score, and two together cap it lower. The point values and load limits are conventions, not validated cut-offs.

## Session analysis

| Step | Method | Basis |
| --- | --- | --- |
| Cleaning | Gaps under 25 s are filled, longer ones stay empty; impossible heart rates are removed | GoldenCheetah defaults [18] |
| Run intervals | Grade-adjusted speed, with short pauses bridged | Minetti 2002 [1], Paterson 1991 [2], tuned on my sessions |
| Climbs | Gain against distance, minimum 0.5 km | GoldenCheetah's climb rule [18] |
| Steady state | Only seconds at least 180 s after a start, stop or surge | About three heart-rate time constants, Hunt 2015 [3], and my own data |
| Durability | Output late in a session against early, by work done | Mateo-March 2022 and 2025 [4, 5], Smyth 2022 [6] |
| Run heat correction | 0.35% per degree above 17.5 C, pace only | Mantzios 2022 [7], checked against Ely 2007 [8] |
| Bike cadence | Shown by gradient, not against one ideal value | Foss 2004 [9], Emanuele 2012 [10], Lucia 2001 [11] |
| Run form | Against my own range at the same pace; no norms by height | Cavanagh 1989 [12]; limits of watch data [13, 14] |
| Load and monotony | Against my own usual range | Foster 1998 [15] |
| Intensity split | Counted by time in zone, and labelled that way | Sylta 2014 [16] |

HRV trends need at least three valid nights a week (Plews 2014 [17]) and vary noticeably from day to day
(Buchheit 2014 [19]).

## Thresholds

- **Bike FTP** is the value from the last formal test. Training sessions only raise or lower the confidence in it.
- **Run threshold pace** comes from the best qualifying effort in a 90-day window, using a critical speed model.
  An easy session can raise the lower bound but never pulls the estimate down. Critical speed from training data has an
  error of about 8% in marathon prediction (Smyth 2020 [20]).
- **Run threshold heart rate** from a 30-minute effort carries an error of about 8 bpm (McGehee 2005 [21]).
- **Swim threshold pace** is the value set in Intervals.icu. There is no swim test behind it.

The dashboard shows a range with its most likely part, not a single exact number.

## Race estimate

The bike time comes from a physics model (power, weight, drag, rolling resistance, gradient, wind) run over the
[official 2026 course file](https://israman.co.il/maps/Challenge_ISRAMAN_2026_-_90K___BIKE_HALF_DISTANCE_NEW_MAP.gpx).
It was compared with my own rides on the course and with public results and ride files of other athletes.
Wind on race day and the run after the bike remain open questions, so the estimate is a range.

Research behind the pacing and fuelling assumptions:

- Suriano 2007, variable power and the run that follows [22]
- Bernard 2007, running after cycling [23]
- Atkinson 2007, more power on hills [24]
- Clark 2019, carbohydrate and the power-duration relationship [25]
- Jeukendrup 2014, carbohydrate intake during exercise [26]

## Not computed, and why

| Item | Why |
| --- | --- |
| Heart rate corrected for heat | No reliable value per degree was found |
| Ideal cadence or run form by height | Height does not predict stride well [12] |
| Injury risk from load ratios | The common limits come from team sports, so no risk claim is made |
| A single "decoupling is good" line | The usual 5% line is a coaching rule, not a validated limit |
| Garmin Training Effect and Training Readiness | No independent validation was found |

Body Battery has no independent validation either. It is still a small part of the readiness score.

## References

Several papers were read as abstracts only, because no open full text was available. They are marked (abstract).

1. Minetti 2002, energy cost of walking and running on slopes. [PubMed](https://pubmed.ncbi.nlm.nih.gov/12183501/) (abstract)
2. Paterson and Whipp 1991, oxygen uptake at the start and end of exercise. [PubMed](https://pubmed.ncbi.nlm.nih.gov/1822539/) (abstract)
3. Hunt 2015, heart rate dynamics on a treadmill. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4687158/)
4. Mateo-March 2022, power profile of professional cyclists under fatigue. [PubMed](https://pubmed.ncbi.nlm.nih.gov/35240578/) (abstract)
5. Mateo-March 2025, durability in professional cyclists. [PubMed](https://pubmed.ncbi.nlm.nih.gov/40148210/) (abstract)
6. Smyth 2022, durability in 82,303 marathon runners. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9388405/)
7. Mantzios 2022, weather and endurance running performance. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8677617/) (abstract)
8. Ely 2007, weather and marathon performance. [PubMed](https://pubmed.ncbi.nlm.nih.gov/17473775/) (abstract)
9. Foss and Hallen 2004, economical cadence and workload. [PubMed](https://pubmed.ncbi.nlm.nih.gov/15232702/) (abstract)
10. Emanuele 2012, chosen and optimal cadence. [PubMed](https://pubmed.ncbi.nlm.nih.gov/22868209/) (abstract)
11. Lucia 2001, cadence in professional cycling. [PubMed](https://pubmed.ncbi.nlm.nih.gov/11474339/) (abstract)
12. Cavanagh and Kram 1989, stride length and body dimensions. [PubMed](https://pubmed.ncbi.nlm.nih.gov/2674599/) (abstract)
13. Smith 2022, wearables and vertical oscillation. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9671438/)
14. Meingast 2025, smartwatches against foot sensors. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12431447/) (abstract)
15. Foster 1998, training load and overtraining. [PubMed](https://pubmed.ncbi.nlm.nih.gov/9662690/) (abstract)
16. Sylta 2014, three ways to count training intensity. [PubMed](https://pubmed.ncbi.nlm.nih.gov/24408353/) (abstract)
17. Plews 2014, how many HRV days are needed. [PubMed](https://pubmed.ncbi.nlm.nih.gov/24334285/) (abstract)
18. GoldenCheetah, open-source training software. [Source code](https://github.com/GoldenCheetah/GoldenCheetah)
19. Buchheit 2014, monitoring training with heart rate measures. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3936188/)
20. Smyth and Muniz-Pumares 2020, critical speed from training data. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7664951/)
21. McGehee 2005, estimating the lactate threshold. [PubMed](https://pubmed.ncbi.nlm.nih.gov/16095403/) (abstract)
22. Suriano 2007. [PubMed](https://pubmed.ncbi.nlm.nih.gov/16914374/) (abstract)
23. Bernard 2007. [HAL](https://hal.science/hal-01708106/document)
24. Atkinson 2007. [PubMed](https://pubmed.ncbi.nlm.nih.gov/17133287/) (abstract)
25. Clark 2019. [PubMed](https://pubmed.ncbi.nlm.nih.gov/31295069/) (abstract)
26. Jeukendrup 2014. [PubMed](https://pubmed.ncbi.nlm.nih.gov/24791914/) (abstract)

Tool documentation: [Intervals.icu on decoupling](https://forum.intervals.icu/t/1823) and
[on its power model](https://forum.intervals.icu/t/1680), [Open-Meteo](https://open-meteo.com/).
