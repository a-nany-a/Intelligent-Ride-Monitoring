# Ride report: run_20261004T173822

## Overall riding quality: **7.4 / 10**

Duration 3.2 min, about 0.6 km, top speed 23 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 2 |
| left_turn | 0 |
| right_turn | 0 |
| u_turn | 2 |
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
| smoothness | **6.3** | jerkiness while riding straight (6 events) | 0.45 / 0.71 g/s | typical 0.49 g/s |
| braking | **10.0** | hardest slow-down before a stop (2 events) | 0.05 / 0.10 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (2 events) | 0.06 / 0.08 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.7** | sideways g-force in turns (2 events) | 0.11 / 0.13 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (2 events) | 32.01 / 36.48 deg/s^2 | typical 27.55 deg/s^2 |
| speed_breakers | **4.5** | speed over speed breakers (8 events) | 12.10 / 16.38 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (8 events) | 1.46 / 2.53 g | typical 1.40 g |
| (info, not scored) | | speed going into turns (2 events) | 4.9 / 8.1 km/h | typical 10.1 km/h |

## Tips

- You took speed breakers with a harder jolt than most riders (median 1.46 g, worst 2.53 g, typical 1.40 g). Slow down more and stay relaxed on the bike.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 161.0-162.5 s | 159.8 s | speed_breaker | vertical jolt over speed breakers: 2.53 g | 1.0 |
| 104.5-113.0 s | 103.3 s | straight | jerkiness while riding straight: 0.71 g/s | 1.0 |
| 53.5-55.0 s | 52.3 s | speed_breaker | speed over speed breakers: 16.38 km/h | 1.0 |
| 178.5-185.5 s | 177.3 s | u_turn | jerky steering in turns: 36.48 deg/s^2 | 1.9 |
| 38.5-40.5 s | 37.3 s | speed_breaker | vertical jolt over speed breakers: 1.71 g | 2.8 |
