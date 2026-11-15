## Uploaded references

| File | Source | Relevance |
| --- | --- | --- |
| `paper.pdf` | Patorkar, Gangisetty and Jawahar, *MOTOR: A Multimodal Dataset for Two-Wheeler Rider Behavior Understanding*, arXiv:2605.2550 (2026). https://varuniith.github.io/MOTOR-Dataset/ | Motivates retaining synchronized video and raw GPS, accelerometer, and gyroscope telemetry rather than only a resampled fused record. |
| `paper2.pdf` | Jain, Palla and Gangadharan, *Efficient Time Series Transformer Architecture for Generalised Two-Wheeler Driving Event Recognition* (uploaded manuscript). | Motivates the 3-axis accelerometer/gyroscope collection, GPS-derived speed, and varied real-world riding data needed for later event recognition. |
| `3DPrint Case/` | [GRABCAD](https://grabcad.com/library/raspberry-pi-4-case-4), Ankit Jangid  | Design for our 3D printed Raspberry Pi Case |
| `3DPrint CM/` | [printables.com](https://www.printables.com/model/557381-case-for-raspberry-pi-camera-module-3), FreyCraft | Design for our 3D printed Camera Module Case |

The collection software therefore retains raw IMU readings, each GPS RMC sentence, camera frame PTS, a shared monotonic clock, and a visual/IMU synchronization cue. 

Codex, Claude, Gemini have assisted with implementing this collection workflow; its constraints and run procedure are documented in `Code/DataCollector/setup.md`.
