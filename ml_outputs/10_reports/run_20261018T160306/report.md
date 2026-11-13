# Ride report: run_20261018T160306

## Overall riding quality: **10.0 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 16:03:10 IST on 2026-10-18, duration 7.7 min, about 1.8 km, top speed 32 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **10.0**. No harsh or critical moments, no penalty.

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left turn | 6 |
| right turn | 5 |
| U-turn | 0 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 16:03:10 | 4.0 s | -1.1 s | hardest slow-down before a stop 0.01 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 2 | stop | 0:06.0 | 16:03:16 | 17.5 s | 4.5 s | hardest slow-down before a stop 0.02 g (10.0); hardest acceleration after a stop 0.13 g (10.0) |
| 3 | left turn | 0:23.5 | 16:03:33 | 4.0 s | 21.9 s | speed going into turns 1.55 km/h |
| 4 | left turn | 1:35.5 | 16:04:45 | 6.0 s | 94.0 s | speed going into turns 8.23 km/h |
| 5 | right turn | 2:49.5 | 16:05:59 | 5.5 s | 167.9 s | speed going into turns 16.89 km/h |
| 6 | right turn | 3:39.5 | 16:06:49 | 7.5 s | 217.9 s | speed going into turns 10.65 km/h |
| 7 | right turn | 4:15.5 | 16:07:25 | 9.0 s | 253.9 s | speed going into turns 8.13 km/h |
| 8 | left turn | 4:53.0 | 16:08:03 | 4.5 s | 291.4 s | speed going into turns 6.48 km/h |
| 9 | right turn | 4:58.5 | 16:08:08 | 7.0 s | 296.9 s | speed going into turns 2.62 km/h |
| 10 | left turn | 5:31.5 | 16:08:41 | 6.0 s | 329.9 s | speed going into turns 6.30 km/h |
| 11 | left turn | 6:04.5 | 16:09:14 | 5.5 s | 362.9 s | speed going into turns 18.32 km/h |
| 12 | left turn | 7:10.5 | 16:10:20 | 5.0 s | 428.9 s | speed going into turns 11.63 km/h |
| 13 | right turn | 7:18.5 | 16:10:28 | 2.0 s | 436.9 s | speed going into turns 4.69 km/h |
| 14 | stop | 7:20.5 | 16:10:30 | 21.5 s | 438.9 s | hardest slow-down before a stop 0.05 g (10.0); hardest acceleration after a stop 0.00 g (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 |  | closest person ahead while speeding up (1) | 6.01 / 6.01 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (1) | 5.05 / 5.05 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (1) | 7.69 / 7.69 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (3) | 0.02 / 0.05 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **10.0** | hardest acceleration after a stop (3) | 0.02 / 0.13 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| turns | 0.20 | n/a | no such events | | | |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
