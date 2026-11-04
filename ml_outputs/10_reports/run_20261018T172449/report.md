# Ride report: run_20261018T172449

## Overall riding quality: **6.6 / 10**

Duration 8.1 min, about 1.3 km, top speed 21 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 2 |
| left_turn | 1 |
| right_turn | 2 |
| u_turn | 1 |
| speed_breaker | 4 |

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
| smoothness | **3.4** | jerkiness while riding straight (8 events) | 0.33 / 0.45 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (2 events) | 0.06 / 0.09 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (2 events) | 0.04 / 0.08 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **6.4** | sideways g-force in turns (4 events) | 0.13 / 0.18 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (4 events) | 33.06 / 39.68 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.4** | speed over speed breakers (4 events) | 11.60 / 14.00 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (4 events) | 1.26 / 2.16 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (4 events) | 9.1 / 13.0 km/h | typical 10.1 km/h |

## Tips

- Your riding on straight roads was jerkier than most rides (median 0.33 g/s, worst 0.45 g/s, typical 0.30 g/s). Keep the throttle steady and avoid sudden speed changes.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 179.0-274.5 s | 177.0 s | straight | jerkiness while riding straight: 0.45 g/s | 1.0 |
| 383.0-385.0 s | 381.0 s | speed_breaker | vertical jolt over speed breakers: 2.16 g | 1.0 |
| 444.5-451.0 s | 442.5 s | left_turn | jerky steering in turns: 39.68 deg/s^2 | 1.2 |
| 58.5-155.5 s | 56.5 s | straight | jerkiness while riding straight: 0.36 g/s | 1.6 |
| 354.5-365.5 s | 352.5 s | u_turn | jerky steering in turns: 34.65 deg/s^2 | 1.7 |
