# Ride report: run_20261003T173043

## Overall riding quality: **7.0 / 10**

Duration 5.9 min, about 1.4 km, top speed 28 km/h, video used: no.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 4 |
| right_turn | 3 |
| u_turn | 0 |
| speed_breaker | 19 |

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
| smoothness | **4.5** | jerkiness while riding straight (21 events) | 0.50 / 0.78 g/s | typical 0.49 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.04 / 0.05 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.07 / 0.11 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.2** | sideways g-force in turns (7 events) | 0.15 / 0.16 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (7 events) | 30.37 / 62.69 deg/s^2 | typical 27.55 deg/s^2 |
| speed_breakers | **4.6** | speed over speed breakers (19 events) | 15.28 / 19.36 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (19 events) | 1.31 / 3.06 g | typical 1.40 g |
| (info, not scored) | | speed going into turns (7 events) | 10.5 / 16.1 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.50 g/s, worst 0.78 g/s, typical 0.49 g/s). Keep the throttle steady and avoid sudden speed changes.
- You crossed speed breakers faster than most riders (median 15.28 km/h, worst 19.36 km/h, typical 11.31 km/h). Slow to walking pace before the bump.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 35.5-37.5 s | - | speed_breaker | speed over speed breakers: 17.93 km/h | 1.0 |
| 51.0-52.5 s | - | speed_breaker | vertical jolt over speed breakers: 3.06 g | 1.0 |
| 51.0-52.5 s | - | speed_breaker | speed over speed breakers: 18.23 km/h | 1.0 |
| 40.5-42.5 s | - | speed_breaker | speed over speed breakers: 17.37 km/h | 1.0 |
| 103.5-112.5 s | - | left_turn | jerky steering in turns: 62.69 deg/s^2 | 1.0 |
