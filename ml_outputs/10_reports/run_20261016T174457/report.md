# Ride report: run_20261016T174457

## Overall riding quality: **6.9 / 10**

Duration 5.5 min, about 1.2 km, top speed 31 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 6 |
| left_turn | 3 |
| right_turn | 3 |
| u_turn | 2 |
| speed_breaker | 13 |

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
| smoothness | **3.5** | jerkiness while riding straight (10 events) | 0.32 / 0.39 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (6 events) | 0.04 / 0.11 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (6 events) | 0.06 / 0.11 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.9** | sideways g-force in turns (8 events) | 0.12 / 0.16 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (8 events) | 24.62 / 34.38 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.5** | speed over speed breakers (13 events) | 9.58 / 16.64 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (13 events) | 1.51 / 2.03 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (8 events) | 7.8 / 16.3 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.32 g/s, worst 0.39 g/s, typical 0.30 g/s). Keep the throttle steady and avoid sudden speed changes.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 47.5-49.5 s | 46.1 s | speed_breaker | speed over speed breakers: 16.64 km/h | 1.0 |
| 190.0-194.0 s | 188.6 s | straight | jerkiness while riding straight: 0.39 g/s | 1.1 |
| 49.5-74.5 s | 48.1 s | straight | jerkiness while riding straight: 0.37 g/s | 1.4 |
| 199.0-201.5 s | 197.6 s | speed_breaker | vertical jolt over speed breakers: 2.03 g | 1.4 |
| 113.0-115.0 s | 111.6 s | speed_breaker | vertical jolt over speed breakers: 1.94 g | 1.7 |
