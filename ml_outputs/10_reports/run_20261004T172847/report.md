# Ride report: run_20261004T172847

## Overall riding quality: **6.5 / 10**

Duration 7.6 min, about 1.3 km, top speed 21 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 5 |
| left_turn | 5 |
| right_turn | 3 |
| u_turn | 2 |
| speed_breaker | 15 |

## Harsh events: 1 (0.8 per km)

| type | harsh limit | count |
|---|---|---|
| hardest slow-down before a stop | 0.30 g | 0 |
| hardest acceleration after a stop | 0.30 g | 1 |
| sideways g-force in turns | 0.35 g | 0 |

## Scores per category

Braking, starting and turn g-force are scored against fixed limits: 10 = at or below the 'fine' limit, 1 = at or above the 'harsh' limit (config.yaml quality.absolute). Smoothness, steering jerk and speed breakers are scored against our 22 recorded rides: 10 = smoother than every comparable event, 5 = typical, 1 = rougher than all of them. Jerk, steering-jerk, turn g-force and bump jolt depend on the scooter itself, so the relative ones are compared only with rides on the same scooter.

| category | score | what was measured | this ride (median / worst) | reference |
|---|---|---|---|---|
| smoothness | **4.1** | jerkiness while riding straight (15 events) | 0.52 / 0.81 g/s | typical 0.49 g/s |
| braking | **10.0** | hardest slow-down before a stop (5 events) | 0.05 / 0.05 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **8.2** | hardest acceleration after a stop (5 events) | 0.04 / 0.47 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.6** | sideways g-force in turns (10 events) | 0.17 / 0.19 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (10 events) | 34.86 / 48.44 deg/s^2 | typical 27.55 deg/s^2 |
| speed_breakers | **4.1** | speed over speed breakers (15 events) | 13.42 / 16.49 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (15 events) | 1.47 / 2.49 g | typical 1.40 g |
| (info, not scored) | | speed going into turns (10 events) | 11.9 / 15.2 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.52 g/s, worst 0.81 g/s, typical 0.49 g/s). Keep the throttle steady and avoid sudden speed changes.
- You crossed speed breakers faster than most riders (median 13.42 km/h, worst 16.49 km/h, typical 11.31 km/h). Slow to walking pace before the bump.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 0.5-50.5 s | -0.8 s | stop | hardest acceleration after a stop: 0.47 g | 1.0 |
| 51.5-53.0 s | 50.2 s | speed_breaker | speed over speed breakers: 16.49 km/h | 1.0 |
| 128.0-130.5 s | 126.7 s | straight | jerkiness while riding straight: 0.81 g/s | 1.0 |
| 270.0-282.0 s | 268.7 s | u_turn | jerky steering in turns: 48.44 deg/s^2 | 1.0 |
| 370.0-371.5 s | 368.7 s | speed_breaker | speed over speed breakers: 16.49 km/h | 1.0 |
