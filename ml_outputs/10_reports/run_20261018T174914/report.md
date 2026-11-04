# Ride report: run_20261018T174914

## Overall riding quality: **8.0 / 10**

Duration 9.4 min, about 1.9 km, top speed 26 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 2 |
| left_turn | 4 |
| right_turn | 5 |
| u_turn | 1 |
| speed_breaker | 18 |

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
| smoothness | **6.6** | jerkiness while riding straight (15 events) | 0.28 / 0.45 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (2 events) | 0.04 / 0.08 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (2 events) | 0.05 / 0.09 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **8.2** | sideways g-force in turns (10 events) | 0.10 / 0.14 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (10 events) | 20.27 / 53.44 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.6** | speed over speed breakers (18 events) | 8.95 / 19.03 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (18 events) | 1.46 / 2.16 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (10 events) | 7.9 / 14.6 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 147.0-152.0 s | 146.2 s | straight | jerkiness while riding straight: 0.45 g/s | 1.0 |
| 217.0-217.5 s | 216.2 s | speed_breaker | speed over speed breakers: 19.03 km/h | 1.0 |
| 414.5-415.5 s | 413.7 s | left_turn | jerky steering in turns: 53.44 deg/s^2 | 1.0 |
| 334.5-336.5 s | 333.7 s | speed_breaker | vertical jolt over speed breakers: 2.16 g | 1.0 |
| 152.0-153.5 s | 151.2 s | speed_breaker | vertical jolt over speed breakers: 2.11 g | 1.0 |
