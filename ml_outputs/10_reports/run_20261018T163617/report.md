# Ride report: run_20261018T163617

## Overall riding quality: **7.9 / 10**

Duration 8.2 min, about 1.5 km, top speed 21 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 3 |
| right_turn | 3 |
| u_turn | 2 |
| speed_breaker | 8 |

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
| smoothness | **6.8** | jerkiness while riding straight (12 events) | 0.27 / 0.44 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.08 / 0.11 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.11 / 0.13 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.0** | sideways g-force in turns (8 events) | 0.10 / 0.17 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (8 events) | 29.47 / 44.19 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **6.7** | speed over speed breakers (8 events) | 10.37 / 15.77 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (8 events) | 1.19 / 1.75 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (8 events) | 8.8 / 14.7 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 119.5-123.5 s | 117.5 s | straight | jerkiness while riding straight: 0.44 g/s | 1.0 |
| 344.0-350.0 s | 342.1 s | u_turn | jerky steering in turns: 44.19 deg/s^2 | 1.0 |
| 464.5-466.0 s | 462.6 s | left_turn | jerky steering in turns: 43.71 deg/s^2 | 1.0 |
| 456.0-461.5 s | 454.1 s | left_turn | jerky steering in turns: 39.21 deg/s^2 | 1.3 |
| 331.5-332.5 s | 329.6 s | speed_breaker | speed over speed breakers: 15.77 km/h | 1.5 |
