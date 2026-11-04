# Ride report: run_20261018T173551

## Overall riding quality: **6.9 / 10**

Duration 12.7 min, about 2.6 km, top speed 25 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 6 |
| left_turn | 5 |
| right_turn | 6 |
| u_turn | 0 |
| speed_breaker | 9 |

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
| smoothness | **3.3** | jerkiness while riding straight (19 events) | 0.33 / 0.65 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (6 events) | 0.07 / 0.14 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (6 events) | 0.07 / 0.09 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.8** | sideways g-force in turns (11 events) | 0.13 / 0.22 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (11 events) | 22.65 / 34.65 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.9** | speed over speed breakers (9 events) | 8.91 / 15.82 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (9 events) | 1.48 / 2.33 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (11 events) | 14.0 / 17.1 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.33 g/s, worst 0.65 g/s, typical 0.30 g/s). Keep the throttle steady and avoid sudden speed changes.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 376.5-378.5 s | 375.0 s | speed_breaker | vertical jolt over speed breakers: 2.33 g | 1.0 |
| 370.0-376.5 s | 368.5 s | straight | jerkiness while riding straight: 0.46 g/s | 1.0 |
| 585.5-591.5 s | 584.0 s | straight | jerkiness while riding straight: 0.52 g/s | 1.0 |
| 504.5-512.0 s | 503.0 s | straight | jerkiness while riding straight: 0.48 g/s | 1.0 |
| 584.0-585.5 s | 582.5 s | speed_breaker | vertical jolt over speed breakers: 2.27 g | 1.0 |
