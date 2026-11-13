# Ride report: run_20261018T155402

## Overall riding quality: **9.9 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 15:54:06 IST on 2026-10-18, duration 8.3 min, about 1.9 km, top speed 24 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **9.9**. No harsh or critical moments, no penalty.

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 6 |
| left turn | 5 |
| right turn | 3 |
| U-turn | 1 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 15:54:06 | 1.5 s | -0.9 s | hardest slow-down before a stop 0.00 g (10.0); hardest acceleration after a stop 0.02 g (10.0) |
| 2 | stop | 0:04.0 | 15:54:10 | 10.0 s | 2.6 s | hardest slow-down before a stop 0.02 g (10.0); hardest acceleration after a stop 0.04 g (10.0) |
| 3 | stop | 0:19.5 | 15:54:25 | 2.5 s | 18.1 s | hardest slow-down before a stop 0.03 g (10.0); hardest acceleration after a stop 0.17 g (9.0) |
| 4 | stop | 0:25.0 | 15:54:31 | 1.5 s | 23.6 s | hardest slow-down before a stop 0.03 g (10.0); hardest acceleration after a stop 0.17 g (9.0) |
| 5 | left turn | 0:26.5 | 15:54:32 | 4.0 s | 25.1 s | speed going into turns 1.64 km/h |
| 6 | right turn | 1:29.0 | 15:55:35 | 18.5 s | 87.6 s | speed going into turns 15.76 km/h; closest vehicle ahead while speeding up 19.17 m (10.0) |
| 7 | right turn | 2:51.5 | 15:56:57 | 5.5 s | 170.1 s | speed going into turns 16.11 km/h |
| 8 | right turn | 4:27.5 | 15:58:33 | 4.0 s | 266.1 s | speed going into turns 9.52 km/h |
| 9 | stop | 5:09.0 | 15:59:15 | 9.0 s | 307.6 s | hardest slow-down before a stop 0.06 g (10.0); hardest acceleration after a stop 0.06 g (10.0) |
| 10 | U-turn | 5:18.0 | 15:59:24 | 7.5 s | 316.6 s | speed going into turns 1.81 km/h |
| 11 | left turn | 5:48.0 | 15:59:54 | 1.0 s | 346.6 s | speed going into turns 9.13 km/h |
| 12 | left turn | 5:50.0 | 15:59:56 | 5.5 s | 348.6 s | speed going into turns 8.80 km/h |
| 13 | left turn | 6:29.5 | 16:00:35 | 6.0 s | 388.1 s | speed going into turns 11.87 km/h; closest person ahead while speeding up 11.92 m (10.0); time to contact with a person in the path 14.95 s (10.0) |
| 14 | left turn | 7:44.5 | 16:01:50 | 4.5 s | 463.1 s | speed going into turns 10.29 km/h |
| 15 | stop | 7:54.5 | 16:02:00 | 20.0 s | 473.1 s | hardest slow-down before a stop 0.06 g (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 |  | closest person ahead while speeding up (3) | 9.88 / 8.16 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (1) | 2.98 / 2.98 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (1) | 7.44 / 7.44 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (6) | 0.03 / 0.06 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **9.5** | hardest acceleration after a stop (5) | 0.06 / 0.17 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| turns | 0.20 |  | closest person ahead while speeding up (1) | 11.92 / 11.92 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (1) | 14.95 / 14.95 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (1) | 19.17 / 19.17 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
