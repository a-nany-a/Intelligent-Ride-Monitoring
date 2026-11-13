# Ride report: run_20261018T154542

## Overall riding quality: **9.4 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 15:45:46 IST on 2026-10-18, duration 7.9 min, about 1.5 km, top speed 25 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **9.4**. No harsh or critical moments, no penalty.

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 7 |
| left turn | 5 |
| right turn | 4 |
| U-turn | 1 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 15:45:46 | 3.0 s | -1.1 s | hardest slow-down before a stop 0.00 g (10.0); hardest acceleration after a stop 0.10 g (10.0) |
| 2 | stop | 0:13.5 | 15:45:59 | 4.5 s | 11.9 s | hardest slow-down before a stop 0.06 g (10.0); hardest acceleration after a stop 0.05 g (10.0) |
| 3 | stop | 0:28.0 | 15:46:14 | 9.0 s | 26.4 s | hardest slow-down before a stop 0.04 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 4 | stop | 0:39.0 | 15:46:25 | 2.0 s | 37.5 s | hardest slow-down before a stop 0.02 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 5 | stop | 0:43.0 | 15:46:29 | 10.0 s | 41.5 s | hardest slow-down before a stop 0.02 g (10.0); hardest acceleration after a stop 0.08 g (10.0) |
| 6 | left turn | 0:53.0 | 15:46:39 | 5.0 s | 51.5 s | speed going into turns 2.37 km/h |
| 7 | U-turn | 1:39.0 | 15:47:25 | 7.5 s | 97.5 s | speed going into turns 7.97 km/h |
| 8 | stop | 1:46.5 | 15:47:32 | 16.0 s | 105.0 s | hardest slow-down before a stop 0.07 g (10.0); hardest acceleration after a stop 0.05 g (10.0) |
| 9 | right turn | 2:03.5 | 15:47:49 | 4.5 s | 122.0 s | speed going into turns 3.41 km/h |
| 10 | right turn | 2:57.5 | 15:48:43 | 6.5 s | 175.9 s | speed going into turns 12.90 km/h |
| 11 | right turn | 4:43.0 | 15:50:29 | 3.0 s | 281.4 s | speed going into turns 8.57 km/h |
| 12 | left turn | 5:11.0 | 15:50:57 | 3.0 s | 309.4 s | speed going into turns 8.36 km/h |
| 13 | right turn | 5:18.0 | 15:51:04 | 5.0 s | 316.4 s | speed going into turns 2.48 km/h |
| 14 | left turn | 5:42.5 | 15:51:28 | 3.5 s | 340.9 s | speed going into turns 7.54 km/h |
| 15 | left turn | 6:17.5 | 15:52:03 | 6.5 s | 375.9 s | speed going into turns 14.12 km/h |
| 16 | stop | 7:45.0 | 15:53:31 | 4.0 s | 463.4 s | hardest slow-down before a stop 0.07 g (10.0); hardest acceleration after a stop 0.13 g (10.0); closest person ahead while speeding up 4.02 m (4.1); time to contact with a person in the path 11.86 s (10.0) |
| 17 | left turn | 7:49.0 | 15:53:35 | 3.5 s | 467.4 s | speed going into turns 2.01 km/h; closest person ahead while speeding up 4.02 m (4.1); time to contact with a person in the path 11.86 s (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 |  | time to contact with a person in the path (2) | 3.43 / 3.03 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (7) | 0.04 / 0.07 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **8.0** | closest person ahead while speeding up (1) | 4.02 / 4.02 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (1) | 11.86 / 11.86 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | hardest acceleration after a stop (7) | 0.05 / 0.13 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| turns | 0.20 |  | closest person ahead while speeding up (1) | 4.02 / 4.02 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (1) | 11.86 / 11.86 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
