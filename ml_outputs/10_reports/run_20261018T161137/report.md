# Ride report: run_20261018T161137

## Overall riding quality: **9.9 / 10** (PARTIAL: only 2 of 5 categories could be measured, do not compare with full scores)

Duration 7.0 min, about 1.6 km, top speed 28 km/h, video used: yes.

> Note: the IMU on this ride was shaking/clipping (loose mount), so jerk, steering-jerk, turn g-force and bump-jolt are left out. The score uses only the GPS-speed-based metrics.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 4 |
| left_turn | 3 |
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
| braking | **10.0** | hardest slow-down before a stop (4 events) | 0.06 / 0.09 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **9.5** | hardest acceleration after a stop (4 events) | 0.15 / 0.17 g | fine <= 0.15, harsh >= 0.30 g |
| turns | n/a | no such events in this ride | | |
| speed_breakers | n/a | no such events in this ride | | |
| (info, not scored) | | speed going into turns (8 events) | 10.6 / 16.6 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 0.5-43.0 s | -1.0 s | stop | hardest acceleration after a stop: 0.17 g | 9.0 |
| 44.5-46.0 s | 43.0 s | stop | hardest acceleration after a stop: 0.17 g | 9.0 |
| 0.5-43.0 s | -1.0 s | stop | hardest slow-down before a stop: 0.00 g | 10.0 |
| 44.5-46.0 s | 43.0 s | stop | hardest slow-down before a stop: 0.05 g | 10.0 |
| 289.0-299.5 s | 287.5 s | stop | hardest slow-down before a stop: 0.09 g | 10.0 |
