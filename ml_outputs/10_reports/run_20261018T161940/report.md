# Ride report: run_20261018T161940

## Overall riding quality: **7.1 / 10**

Duration 7.2 min, about 1.9 km, top speed 30 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 3 |
| right_turn | 4 |
| u_turn | 1 |
| speed_breaker | 5 |

## Harsh events: 1 (0.5 per km)

| type | harsh limit | count |
|---|---|---|
| hardest slow-down before a stop | 0.30 g | 0 |
| hardest acceleration after a stop | 0.30 g | 0 |
| sideways g-force in turns | 0.35 g | 1 |

## Scores per category

Braking, starting and turn g-force are scored against fixed limits: 10 = at or below the 'fine' limit, 1 = at or above the 'harsh' limit (config.yaml quality.absolute). Smoothness, steering jerk and speed breakers are scored against our 22 recorded rides: 10 = smoother than every comparable event, 5 = typical, 1 = rougher than all of them. Jerk, steering-jerk, turn g-force and bump jolt depend on the scooter itself, so the relative ones are compared only with rides on the same scooter.

| category | score | what was measured | this ride (median / worst) | reference |
|---|---|---|---|---|
| smoothness | **5.4** | jerkiness while riding straight (9 events) | 0.30 / 0.43 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.04 / 0.13 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.06 / 0.10 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.5** | sideways g-force in turns (8 events) | 0.15 / 0.37 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (8 events) | 31.70 / 43.63 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **4.5** | speed over speed breakers (5 events) | 10.81 / 14.36 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (5 events) | 1.57 / 1.83 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (8 events) | 11.9 / 26.0 km/h | typical 10.1 km/h |

## Tips

- You took speed breakers with a harder jolt than most riders (median 1.57 g, worst 1.83 g, typical 1.45 g). Slow down more and stay relaxed on the bike.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 37.0-49.5 s | 35.5 s | straight | jerkiness while riding straight: 0.40 g/s | 1.0 |
| 316.0-317.5 s | 314.5 s | left_turn | jerky steering in turns: 43.63 deg/s^2 | 1.0 |
| 340.5-390.5 s | 339.0 s | straight | jerkiness while riding straight: 0.43 g/s | 1.0 |
| 390.5-399.0 s | 389.0 s | left_turn | sideways g-force in turns: 0.37 g | 1.0 |
| 275.5-277.5 s | 274.0 s | right_turn | jerky steering in turns: 40.27 deg/s^2 | 1.0 |
