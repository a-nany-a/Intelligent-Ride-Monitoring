# Ride report: run_20261016T175118

## Overall riding quality: **6.3 / 10**

Duration 5.7 min, about 1.2 km, top speed 26 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 1 |
| right_turn | 1 |
| u_turn | 1 |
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
| smoothness | **2.4** | jerkiness while riding straight (9 events) | 0.34 / 0.45 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.04 / 0.11 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **9.9** | hardest acceleration after a stop (3 events) | 0.06 / 0.15 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.3** | sideways g-force in turns (3 events) | 0.16 / 0.17 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (3 events) | 27.89 / 29.12 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **4.1** | speed over speed breakers (8 events) | 12.38 / 16.63 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (8 events) | 1.68 / 2.47 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (3 events) | 11.4 / 13.9 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.34 g/s, worst 0.45 g/s, typical 0.30 g/s). Keep the throttle steady and avoid sudden speed changes.
- You crossed speed breakers faster than most riders (median 12.38 km/h, worst 16.63 km/h, typical 11.31 km/h). Slow to walking pace before the bump.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 110.0-136.5 s | 108.5 s | straight | jerkiness while riding straight: 0.40 g/s | 1.0 |
| 228.0-231.0 s | 226.5 s | straight | jerkiness while riding straight: 0.45 g/s | 1.0 |
| 200.5-202.0 s | 199.0 s | speed_breaker | speed over speed breakers: 16.63 km/h | 1.0 |
| 161.5-163.0 s | 160.0 s | speed_breaker | vertical jolt over speed breakers: 2.47 g | 1.0 |
| 227.0-228.0 s | 225.5 s | speed_breaker | speed over speed breakers: 16.11 km/h | 1.1 |
