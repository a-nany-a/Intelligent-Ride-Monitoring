# Ride report: run_20261003T172454

## Overall riding quality: **7.3 / 10**

Duration 2.9 min, about 0.5 km, top speed 25 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 6 |
| left_turn | 0 |
| right_turn | 0 |
| u_turn | 2 |
| speed_breaker | 10 |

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
| smoothness | **5.6** | jerkiness while riding straight (7 events) | 0.47 / 0.55 g/s | typical 0.49 g/s |
| braking | **10.0** | hardest slow-down before a stop (6 events) | 0.08 / 0.14 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **8.7** | hardest acceleration after a stop (6 events) | 0.11 / 0.28 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.4** | sideways g-force in turns (2 events) | 0.12 / 0.14 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (2 events) | 28.99 / 40.26 deg/s^2 | typical 27.55 deg/s^2 |
| speed_breakers | **5.0** | speed over speed breakers (10 events) | 10.44 / 17.12 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (10 events) | 1.51 / 2.87 g | typical 1.40 g |
| (info, not scored) | | speed going into turns (2 events) | 4.5 / 7.3 km/h | typical 10.1 km/h |

## Tips

- You took speed breakers with a harder jolt than most riders (median 1.51 g, worst 2.87 g, typical 1.40 g). Slow down more and stay relaxed on the bike.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 55.5-58.0 s | 54.6 s | speed_breaker | speed over speed breakers: 16.66 km/h | 1.0 |
| 30.0-30.5 s | 29.1 s | speed_breaker | vertical jolt over speed breakers: 2.87 g | 1.0 |
| 112.5-115.0 s | 111.6 s | speed_breaker | vertical jolt over speed breakers: 2.45 g | 1.0 |
| 139.0-140.5 s | 138.1 s | speed_breaker | speed over speed breakers: 17.12 km/h | 1.0 |
| 89.0-97.5 s | 88.1 s | u_turn | jerky steering in turns: 40.26 deg/s^2 | 1.4 |
