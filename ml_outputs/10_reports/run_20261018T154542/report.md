# Ride report: run_20261018T154542

## Overall riding quality: **10.0 / 10** (PARTIAL: only 2 of 5 categories could be measured, do not compare with full scores)

Duration 7.9 min, about 1.5 km, top speed 25 km/h, video used: yes.

> Note: the IMU on this ride was shaking/clipping (loose mount), so jerk, steering-jerk, turn g-force and bump-jolt are left out. The score uses only the GPS-speed-based metrics.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 7 |
| left_turn | 5 |
| right_turn | 4 |
| u_turn | 1 |
| speed_breaker | 0 |

## Harsh events: 0 (0.0 per km)

| type | harsh limit | count |
|---|---|---|
| hardest slow-down before a stop | 0.30 g | 0 |
| hardest acceleration after a stop | 0.30 g | 0 |
| sideways g-force in turns | 0.35 g | 0 |

## Scores per category

Braking, starting and turn g-force are scored against fixed limits: 10 = at or below the 'fine' limit, 1 = at or above the 'harsh' limit (config.yaml quality.absolute). Smoothness, steering jerk and speed breakers are scored against our 22 recorded rides: 10 = smoother than every comparable event, 5 = typical, 1 = rougher than all of them. Jerk, steering-jerk, turn g-force and bump jolt depend on the scooter itself, so the relative ones are compared only with rides on the same scooter.

| category | score | what was measured | this ride (median / worst) | reference |
|---|---|---|---|---|
| smoothness | n/a | no such events in this ride | | |
| braking | **10.0** | hardest slow-down before a stop (7 events) | 0.04 / 0.07 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (7 events) | 0.05 / 0.13 g | fine <= 0.15, harsh >= 0.30 g |
| turns | n/a | no such events in this ride | | |
| speed_breakers | n/a | no such events in this ride | | |
| (info, not scored) | | speed going into turns (10 events) | 7.8 / 14.1 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 0.5-3.5 s | -1.1 s | stop | hardest slow-down before a stop: 0.00 g | 10.0 |
| 0.5-3.5 s | -1.1 s | stop | hardest acceleration after a stop: 0.10 g | 10.0 |
| 13.5-18.0 s | 11.9 s | stop | hardest slow-down before a stop: 0.06 g | 10.0 |
| 13.5-18.0 s | 11.9 s | stop | hardest acceleration after a stop: 0.05 g | 10.0 |
| 28.0-37.0 s | 26.4 s | stop | hardest slow-down before a stop: 0.04 g | 10.0 |
