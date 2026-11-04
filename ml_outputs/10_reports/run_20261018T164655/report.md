# Ride report: run_20261018T164655

## Overall riding quality: **7.7 / 10**

Duration 8.4 min, about 1.8 km, top speed 28 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 3 |
| left_turn | 3 |
| right_turn | 8 |
| u_turn | 0 |
| speed_breaker | 11 |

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
| smoothness | **6.1** | jerkiness while riding straight (13 events) | 0.27 / 0.41 g/s | typical 0.30 g/s |
| braking | **10.0** | hardest slow-down before a stop (3 events) | 0.08 / 0.13 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (3 events) | 0.09 / 0.14 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **7.5** | sideways g-force in turns (11 events) | 0.14 / 0.23 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (11 events) | 23.48 / 44.81 deg/s^2 | typical 26.63 deg/s^2 |
| speed_breakers | **5.7** | speed over speed breakers (11 events) | 9.00 / 14.70 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (11 events) | 1.30 / 2.52 g | typical 1.45 g |
| (info, not scored) | | speed going into turns (11 events) | 9.6 / 21.0 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 142.0-143.0 s | 140.5 s | speed_breaker | vertical jolt over speed breakers: 2.22 g | 1.0 |
| 187.0-188.5 s | 185.5 s | speed_breaker | vertical jolt over speed breakers: 2.52 g | 1.0 |
| 398.5-462.0 s | 397.0 s | straight | jerkiness while riding straight: 0.41 g/s | 1.0 |
| 323.5-326.0 s | 322.0 s | right_turn | jerky steering in turns: 44.81 deg/s^2 | 1.0 |
| 281.0-283.0 s | 279.5 s | speed_breaker | vertical jolt over speed breakers: 2.06 g | 1.3 |
