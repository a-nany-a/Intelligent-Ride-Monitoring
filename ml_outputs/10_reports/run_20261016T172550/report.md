# Ride report: run_20261016T172550

## Overall riding quality: **7.4 / 10**

Duration 5.5 min, about 1.2 km, top speed 28 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 2 |
| right_turn | 2 |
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
| smoothness | **6.5** | jerkiness while riding straight (12 events) | 0.26 / 0.40 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.04 / 0.07 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.06 / 0.09 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.4** | sideways g-force in turns (6 events) | 0.14 / 0.20 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (6 events) | 33.37 / 42.26 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **4.4** | speed over speed breakers (13 events) | 12.43 / 16.21 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (13 events) | 1.45 / 2.61 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (6 events) | 13.0 / 16.8 km/h | typical 10.1 km/h |

## Tips

- You crossed speed breakers faster than most riders (median 12.43 km/h, worst 16.21 km/h, typical 11.31 km/h). Slow to walking pace before the bump.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 89.0-93.0 s | 87.5 s | right_turn | jerky steering in turns: 42.26 deg/s^2 | 1.0 |
| 157.0-163.0 s | 155.5 s | straight | jerkiness while riding straight: 0.40 g/s | 1.0 |
| 290.0-298.5 s | 288.5 s | u_turn | jerky steering in turns: 41.34 deg/s^2 | 1.0 |
| 288.5-290.0 s | 287.0 s | speed_breaker | vertical jolt over speed breakers: 2.61 g | 1.0 |
| 263.5-265.5 s | 262.0 s | speed_breaker | vertical jolt over speed breakers: 2.32 g | 1.0 |
