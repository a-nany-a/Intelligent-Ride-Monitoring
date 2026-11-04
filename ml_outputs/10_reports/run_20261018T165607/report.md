# Ride report: run_20261018T165607

## Overall riding quality: **7.3 / 10**

Duration 10.1 min, about 2.8 km, top speed 43 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 7 |
| right_turn | 7 |
| u_turn | 1 |
| speed_breaker | 3 |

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
| smoothness | **5.6** | jerkiness while riding straight (15 events) | 0.29 / 0.37 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.10 / 0.12 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **8.8** | hardest acceleration after a stop (3 events) | 0.12 / 0.21 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.8** | sideways g-force in turns (15 events) | 0.18 / 0.32 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (15 events) | 31.20 / 42.20 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.6** | speed over speed breakers (3 events) | 5.97 / 19.26 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (3 events) | 1.35 / 2.22 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (15 events) | 20.0 / 27.8 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 282.0-288.5 s | 280.5 s | u_turn | jerky steering in turns: 42.20 deg/s^2 | 1.0 |
| 302.5-304.0 s | 301.0 s | speed_breaker | speed over speed breakers: 19.26 km/h | 1.0 |
| 302.5-304.0 s | 301.0 s | speed_breaker | vertical jolt over speed breakers: 2.22 g | 1.0 |
| 402.5-408.0 s | 401.0 s | left_turn | jerky steering in turns: 40.60 deg/s^2 | 1.0 |
| 172.0-249.5 s | 170.5 s | straight | jerkiness while riding straight: 0.37 g/s | 1.5 |
