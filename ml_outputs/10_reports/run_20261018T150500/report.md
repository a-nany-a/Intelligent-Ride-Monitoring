# Ride report: run_20261018T150500

## Overall riding quality: **10.0 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 15:29:47 IST on 2026-10-18, duration 3.4 min, about 0.7 km, top speed 26 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **10.0**. No harsh or critical moments, no penalty.

> Gaps to people/vehicles were not measured (no video, no camera sync or no ultralytics).

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 4 |
| left turn | 0 |
| right turn | 1 |
| U-turn | 1 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 15:29:47 | 23.5 s | -1.0 s | hardest slow-down before a stop 0.00 g (10.0); hardest acceleration after a stop 0.08 g (10.0) |
| 2 | right turn | 0:30.5 | 15:30:17 | 10.5 s | 29.0 s | speed going into turns 11.39 km/h |
| 3 | U-turn | 1:28.5 | 15:31:15 | 9.0 s | 87.0 s | speed going into turns 10.43 km/h |
| 4 | stop | 2:48.5 | 15:32:35 | 2.0 s | 167.0 s | hardest slow-down before a stop 0.11 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 5 | stop | 2:51.5 | 15:32:38 | 2.0 s | 170.0 s | hardest slow-down before a stop 0.11 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 6 | stop | 2:55.0 | 15:32:42 | 27.0 s | 173.5 s | hardest slow-down before a stop 0.02 g (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 | n/a | no such events | | | |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (4) | 0.07 / 0.11 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **10.0** | hardest acceleration after a stop (3) | 0.02 / 0.08 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| turns | 0.20 | n/a | no such events | | | |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
