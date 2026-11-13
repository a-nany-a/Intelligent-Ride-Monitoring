# Ride report: run_20261018T161137

## Overall riding quality: **9.8 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 16:11:41 IST on 2026-10-18, duration 7.0 min, about 1.6 km, top speed 28 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **9.8**. No harsh or critical moments, no penalty.

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 4 |
| left turn | 3 |
| right turn | 4 |
| U-turn | 1 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 16:11:41 | 42.5 s | -1.0 s | hardest acceleration after a stop 0.17 g (9.0) |
| 2 | stop | 0:44.5 | 16:12:25 | 1.5 s | 43.0 s | hardest slow-down before a stop 0.05 g (10.0); hardest acceleration after a stop 0.17 g (9.0) |
| 3 | left turn | 0:46.0 | 16:12:27 | 4.0 s | 44.5 s | speed going into turns 1.87 km/h |
| 4 | right turn | 1:49.5 | 16:13:30 | 19.0 s | 108.0 s | speed going into turns 10.12 km/h |
| 5 | right turn | 3:11.0 | 16:14:52 | 6.5 s | 189.5 s | speed going into turns 16.56 km/h |
| 6 | right turn | 3:59.0 | 16:15:40 | 4.0 s | 237.5 s | speed going into turns 11.18 km/h |
| 7 | U-turn | 4:36.0 | 16:16:17 | 8.0 s | 274.5 s | speed going into turns 9.07 km/h |
| 8 | stop | 4:49.0 | 16:16:30 | 10.5 s | 287.5 s | hardest slow-down before a stop 0.09 g (10.0); hardest acceleration after a stop 0.13 g (10.0) |
| 9 | left turn | 5:22.0 | 16:17:03 | 5.5 s | 320.5 s | speed going into turns 14.28 km/h |
| 10 | left turn | 6:29.5 | 16:18:10 | 5.5 s | 388.0 s | speed going into turns 12.17 km/h |
| 11 | right turn | 6:37.0 | 16:18:18 | 1.5 s | 395.5 s | speed going into turns 5.59 km/h |
| 12 | stop | 6:39.5 | 16:18:20 | 17.5 s | 398.0 s | hardest slow-down before a stop 0.07 g (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 |  | closest person ahead while speeding up (3) | 11.15 / 10.40 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (1) | 4.87 / 4.87 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (3) | 0.07 / 0.09 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **9.3** | hardest acceleration after a stop (3) | 0.17 / 0.17 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| turns | 0.20 | n/a | no such events | | | |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
