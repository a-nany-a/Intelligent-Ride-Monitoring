# Ride report: run_20261016T171847

## Overall riding quality: **9.3 / 10** (PARTIAL: only 2 of 5 categories could be measured)

Started 17:18:51 IST on 2026-10-16, duration 3.6 min, about 0.6 km, top speed 26 km/h, video used for event recognition: yes.

Base score (weighted average of the categories): **9.3**. No harsh or critical moments, no penalty.

> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt are left out.

![timeline](timeline.png)

## Critical and harsh moments: 0 critical, 0 harsh (0.0 per km)

None.

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left turn | 0 |
| right turn | 1 |
| U-turn | 3 |
| speed breaker | 0 |

### When each event happened

| # | event | start (ride time) | clock time (IST) | duration | video time | measurements (score, severity) |
|---|---|---|---|---|---|---|
| 1 | stop | 0:00.5 | 17:18:51 | 25.5 s | -1.0 s | hardest acceleration after a stop 0.11 g (10.0); closest vehicle ahead while speeding up 3.15 m (6.2); time to contact with a vehicle in the path 2.48 s (6.9) |
| 2 | right turn | 0:27.0 | 17:19:18 | 2.0 s | 25.5 s | speed going into turns 3.61 km/h; closest vehicle ahead while speeding up 5.10 m (10.0) |
| 3 | U-turn | 1:27.5 | 17:20:18 | 8.0 s | 86.0 s | speed going into turns 10.83 km/h; closest vehicle ahead while speeding up 31.40 m (10.0); time to contact with a vehicle in the path 8.75 s (10.0) |
| 4 | U-turn | 2:35.0 | 17:21:26 | 4.5 s | 153.5 s | speed going into turns 11.79 km/h |
| 5 | stop | 2:39.5 | 17:21:30 | 2.0 s | 158.0 s | hardest slow-down before a stop 0.12 g (10.0); hardest acceleration after a stop 0.08 g (10.0) |
| 6 | U-turn | 2:41.5 | 17:21:32 | 5.0 s | 160.0 s | speed going into turns 1.89 km/h |
| 7 | stop | 2:49.0 | 17:21:40 | 44.5 s | 167.5 s | hardest slow-down before a stop 0.07 g (10.0) |

## Scores per category

Each measurement is scored 1-10. Braking, starting, turn g-force and gaps to people/vehicles use fixed limits; smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). Within a measurement, bad events weigh more than good ones (badness-weighted mean).

| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |
|---|---|---|---|---|---|---|
| smoothness | 0.30 |  | closest person ahead while speeding up (2) | 13.76 / 7.45 m | fine >= 6.0, harsh <= 3.0 m | 0 / 0 |
|  |  |  | time to contact with a person in the path (2) | 3.37 / 2.71 s | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (2) | 2.91 / 2.77 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | time to contact with a vehicle in the path (2) | 1.72 / 1.61 s | fine >= 3.0, harsh <= 1.5 m | 0 / 0 |
| braking | 0.25 | **10.0** | hardest slow-down before a stop (2) | 0.10 / 0.12 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
| starting | 0.10 | **7.7** | hardest acceleration after a stop (2) | 0.10 / 0.11 g | fine <= 0.15, harsh >= 0.30 g | 0 / 0 |
|  |  |  | closest vehicle ahead while speeding up (1) | 3.15 / 3.15 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | time to contact with a vehicle in the path (1) | 2.48 / 2.48 s | fine >= 3.0, harsh <= 1.5 m | 0 / 0 |
| turns | 0.20 |  | closest vehicle ahead while speeding up (2) | 18.25 / 5.10 m | fine >= 4.0, harsh <= 2.0 m | 0 / 0 |
|  |  |  | time to contact with a vehicle in the path (1) | 8.75 / 8.75 s | fine >= 3.0, harsh <= 1.5 m | 0 / 0 |
| speed_breakers | 0.15 | n/a | no such events | | | |

## Tips

- No category scored below 5 and no critical moments.

---
How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality.
