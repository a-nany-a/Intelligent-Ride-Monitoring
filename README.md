# Multimodal Data-Driven Two-Wheeler Driving Event Recognition and Quality Determination

## Team Details
**Course:** Embedded Systems Workshop (ESW)

**Faculty Advisor:** Dr. Deepak Gangadharan

**Teaching Assistant:** Geethika Palla

**Team Members:**
- Ambika S (2025111033)
- Ananya B (2025101061)
- Avani Mandlik (2025111028)
- Tanisha P (2025111024)

## 1. Problem Statement & Motivation

Two-wheeler riders encounter unpredictable road hazards, abrupt traffic maneuvers, and uneven surfaces daily. Relying on a single sensor modality (camera-only or IMU-only) provides an incomplete picture:

Cameras struggle with vertical vibrations, sudden bumps, and night/glare conditions.
IMUs lack spatial and visual traffic context (e.g., proximity to obstacles, traffic lights).

We solve this by building an end-to-end embedded system that:

Captures Synchronized Multimodal Telemetry: Collects high-rate IMU (104 Hz), GPS coordinates/speed (1 Hz), and hardware-encoded 1080p video (30 FPS) unified to a single microsecond-accurate monotonic timebase.
Classifies Key Driving Events: Uses machine learning to detect 6 core riding maneuvers (`Straight`, `Stop`, `Left Turn`, `Right Turn`, `U-Turn`, and `Speed Breaker`).
Determines Objective Riding Quality: Analyzes every detected event window to rate driving performance on an objective 1–10 safety & comfort score, generating automated post-ride diagnostic reports.

## 2. System Architecture
```text

            +----------------------------------------------+
              |           TWO-WHEELER EMBEDDED SYSTEM        |
              +----------------------------------------------+
                     |                 |               |
             [Camera Module 3]    [MPU-6500 IMU]   [u-blox NEO-6M GPS]
               (CSI-2 / 30 FPS)    (I2C / 104 Hz)    (UART / 1 Hz)
                     |                 |               |
                     +--------+--------+---------------+
                              |
                              v
              +----------------------------------------------+
              |         Raspberry Pi 4 / Pi 5 (Linux)        |
              |  Shared Timebase: CLOCK_MONOTONIC (ns error) |
              +----------------------------------------------+
                              |
               +--------------+---------------+
               |                              |
               v                              v
    [sensor_logger.py]            [sync_processor.py]
  High-rate atomic logging       Multi-stream interpolation
               |                              |
               +--------------+---------------+
                              |
                              v
              +----------------------------------------------+
              |             ML & QUALITY PIPELINE            |
              |----------------------------------------------|
              | 1. Feature Extraction: Yaw/Pitch dynamics,  |
              |    speed transients, peak jerk, opt. flow.   |
              | 2. Classifier: LightGBM (sensor_model.pkl).  |
              | 3. Scoring Engine: Jerk, g-force, bump jolt. |
              +----------------------------------------------+
                              |
                              v
              +----------------------------------------------+
              |             POST-RIDE ARTIFACTS              |
              |  - report.md (1-10 Score, harsh maneuvers)   |
              |  - timeline.png (telemetry & detected events)|
              |  - review_720p.mkv & annotated demo videos   |
              +----------------------------------------------+
```

## 3. Repository Structure

```text
├── Code/
│   ├── DataCollector/        # Embedded collection drivers (IMU, GPS, Camera, System Health)
│   ├── Deployment/           # Systemd service unit for headless Pi collection
│   ├── ML/                   # Event classification models, feature extractors, ride report generator
│   │   ├── common/           # Streaming buffers, scoring rules, event post-processing
│   │   ├── models/           # Pre-trained models (sensor_model.pkl, quality_baseline.json)
│   │   └── ride_report.py    # 1-10 Riding score & markdown report generator
│   ├── Testing/              # Diagnostics (IMU 6-pos calibration, GPS satellites, sync audit)
│   ├── config.py             # Global threshold parameters
│   └── main.py               # Video motion & object detection pipeline
├── Demos/                    # Demo video links and visual output snapshots
├── Presentation/             # Final presentation slides (ESW_progress.pdf) & diagrams
├── Resources/                # Literature papers (MOTOR, TST), 3D CAD models, citations
└── runs/                     # Synchronized dataset runs (IMU, GPS, PTS, video)
```

## 4. Machine Learning & Event Detection

The system detects 6 core riding maneuvers:

**Straight Riding:** Consistent heading with forward velocity > 5km/h

**Stops:** Velocity below 2 km/h for ≥ 1.0 s.

**Left & Right Turns:** Integrated yaw rate indicating heading changes between 45∘ and 140∘.

**U-Turns:** Continuous maneuvers with cumulative heading change ≥140∘.

**Speed Breakers (Bumps):** High-frequency vertical acceleration transients detected via adaptive road-noise bandpass filtering (>0.35 g jolt).

### Model Architecture
**Input Window:** 1.5-second sliding windows (156 IMU samples at 104 Hz), sampled every 0.5 s.

**Features:** Forward/lateral/upward accelerations, roll/pitch/yaw angular rates, jerk derivatives, and fused GPS ground speed.

**Classifier:** LightGBM gradient boosted decision forest with majority-vote temporal smoothing.

## 5. Riding Quality Scoring (1–10 Scale)

Beyond simply detecting maneuvers, the system evaluates how safely and smoothly each event was executed by benchmarking against physical comfort thresholds and a baseline of 22 real-world rides:

| Metric | Measurement | Thresholds (Good vs. Harsh) | Impact on Score |
|---|---|---|---|
| **Smoothness** | Mean longitudinal jerk on straights | < 0.25 g/s (Smooth) vs. > 0.50 g/s (Rough) | Comfort Rating |
| **Braking Control** | Peak deceleration prior to stopping | Safe: ≤ 0.15 g \| Harsh: ≥ 0.30 g | Safety Penalty |
| **Starting Control** | Acceleration transient from a stop | Smooth: ≤ 0.15 g \| Abrupt: ≥ 0.30 g | Control Rating |
| **Turn Stability** | Peak lateral g-force & steering jerk | Safe: ≤ 0.20 g \| Aggressive: ≥ 0.35 g | Stability Rating |
| **Speed Breakers** | Crossing speed & vertical jolt | Smooth: < 15 km/h \| Severe jolt: > 0.50 g | Road Handling |

**Scoring Output:** The post-ride analyzer compiles these metrics into an automated Markdown scorecard (`report.md`) with individual sub-scores, harsh event counts, and specific actionable rider tips.

## Quickstart & Execution
For complete step-by-step hardware wiring, serial port setup, and calibration details, please refer to our [📄 Setup Guide](setup.md)

### Quick Execution Summary:
```bash
# 1. Activate Environment
source venv/bin/activate

# 2. Record a Ride (On the vehicle)
python3 Code/DataCollector/sensor_logger.py --duration 300 --gps-lock-timeout 90

# 3. Generate Driving Score Report (After the ride)
python3 Code/ML/ride_report.py runs/run_<timestamp> --model sensor_model.pkl --no-proximity

# 4. View Scorecard
cat ml_outputs/10_reports/run_<timestamp>/report.md
```

## 6. Demos and Deliverables
**Final Presentation:** Available in `Presentation/ESW_final.pdf`.

**Demonstration Videos & Visual Artifacts:** Documented in Demos/README.md with links to annotated ride videos showing real-time event banners, telemetry gauges, and bump alerts.

**Telemetry Visualizations:** Timeline plots (timeline.png) illustrating speed, yaw rate, and vertical acceleration profiles for all test rides.

## 7. AI Usage and Trasperancy