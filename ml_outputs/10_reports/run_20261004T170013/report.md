# Ride report: run_20261004T170013

## Overall riding quality: **7.9 / 10**

Duration 3.8 min, about 0.4 km, top speed 17 km/h, video used: yes.

![timeline](timeline.png)

## Events detected

| event | count |
|---|---|
| stop | 4 |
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
| smoothness | **6.4** | jerkiness while riding straight (8 events) | 0.43 / 0.53 g/s | typical 0.49 g/s |
| braking | **9.9** | hardest slow-down before a stop (4 events) | 0.04 / 0.16 g | fine <= 0.15, harsh >= 0.30 g |
| starting | **10.0** | hardest acceleration after a stop (4 events) | 0.03 / 0.07 g | fine <= 0.15, harsh >= 0.30 g |
| turns | **8.7** | sideways g-force in turns (2 events) | 0.12 / 0.15 g | fine <= 0.20, harsh >= 0.35 g |
|  |  | jerky steering in turns (2 events) | 19.87 / 21.94 deg/s^2 | typical 27.55 deg/s^2 |
| speed_breakers | **5.0** | speed over speed breakers (8 events) | 11.46 / 14.83 km/h | typical 11.31 km/h |
|  |  | vertical jolt over speed breakers (8 events) | 1.44 / 2.63 g | typical 1.40 g |
| (info, not scored) | | speed going into turns (2 events) | 9.2 / 11.0 km/h | typical 10.1 km/h |

## Tips

- No category scored below 5.

## Moments to look at (lowest-scoring events)

| time in ride | video time | event | measurement | score |
|---|---|---|---|---|
| 163.5-165.5 s | 162.6 s | speed_breaker | vertical jolt over speed breakers: 2.63 g | 1.0 |
| 184.5-187.0 s | 183.6 s | speed_breaker | vertical jolt over speed breakers: 2.02 g | 1.8 |
| 172.0-173.5 s | 171.1 s | speed_breaker | speed over speed breakers: 14.83 km/h | 2.3 |
| 155.0-163.5 s | 154.1 s | straight | jerkiness while riding straight: 0.53 g/s | 2.8 |
| 105.0-109.5 s | 104.1 s | straight | jerkiness while riding straight: 0.53 g/s | 3.2 |
