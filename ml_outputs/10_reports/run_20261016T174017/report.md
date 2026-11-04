# Ride report: run_20261016T174017

## Overall riding quality: **7.2 / 10**

Duration 3.8 min, about 0.6 km, top speed 21 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 0 |
| right_turn | 2 |
| u_turn | 0 |
| speed_breaker | 6 |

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
| smoothness | **4.3** | jerkiness while riding straight (6 events) | 0.31 / 0.38 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.06 / 0.08 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.05 / 0.12 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **9.1** | sideways g-force in turns (2 events) | 0.12 / 0.12 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (2 events) | 17.50 / 20.38 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **3.9** | speed over speed breakers (6 events) | 12.16 / 16.80 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (6 events) | 1.70 / 2.09 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (2 events) | 12.3 / 14.7 km/h | typical 10.1 km/h |

## Tips

- You took speed breakers with a harder jolt than most riders (median 1.70 g, worst 2.09 g, typical 1.45 g). Slow down more and stay relaxed on the bike.
- Your riding on straight roads was jerkier than most rides (median 0.31 g/s, worst 0.38 g/s, typical 0.30 g/s). Keep the throttle steady and avoid sudden speed changes.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 168.5-170.0 s | 167.0 s | speed_breaker | speed over speed breakers: 16.80 km/h | 1.0 |
| 91.0-92.5 s | 89.5 s | speed_breaker | vertical jolt over speed breakers: 2.09 g | 1.2 |
| 92.5-95.0 s | 91.0 s | straight | jerkiness while riding straight: 0.38 g/s | 1.3 |
| 168.5-170.0 s | 167.0 s | speed_breaker | vertical jolt over speed breakers: 1.87 g | 2.1 |
| 113.5-115.0 s | 112.0 s | speed_breaker | speed over speed breakers: 14.87 km/h | 2.3 |
