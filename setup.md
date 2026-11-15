# System Setup & Execution Guide

This is the master setup guide to reproduce the hardware configuration, data collection, and post-ride ML driving evaluation.

For specialized deep-dives, see:

- [📄 Hardware & Sensor Calibration Guide](Code/DataCollector/setup.md)
- [📄 ML Pipeline & Model Retraining Guide](Code/ML/README.md)
- [📄 Systemd Background Service Guide](Code/Deployment/sensor-collector.service.example)

## Hardware Pinout & Wiring

| Sensor / Module | Sensor Pin | Raspberry Pi Pin | Interface / Bus | Details |
|---|---|---|---|---|
| **MPU-6500 IMU** | VCC | Pin 1 (3.3V) | 3.3V DC Power | Address `0x68` |
| | GND | Pin 9 (GND) | Ground | Common Ground |
| | SCL | Pin 5 | GPIO 3 (I2C1 SCL) | Onboard pull-ups |
| | SDA | Pin 3 | GPIO 2 (I2C1 SDA) | |
| **u-blox NEO-6M GPS** | VCC | Pin 2 or 4 (5.0V) | 5.0V Power | Powers onboard 3.3V LDO & active antenna |
| | GND | Pin 6 (GND) | Ground | Common Ground |
| | TXD | Pin 10 | GPIO 15 (UART RXD0) | NMEA telemetry stream |
| | RXD | Pin 8 | GPIO 14 (UART TXD0) | Dynamic UBX command tuning |
| **Camera Module 3** | Ribbon Cable | CSI Port | MIPI CSI-2 | 1080p @ 30 FPS H.264 |

> [!IMPORTANT]
> **NEO-6M Antenna Placement & Scooter Hardening:**
> - The ceramic patch antenna must be facing **straight UP toward the open sky** (metallic ground plane on bottom, ceramic square on top).
> - Keep the GPS antenna at least **15–20 cm away** from the Raspberry Pi CPU/USB 3.0 ports and camera ribbon cable to prevent RF desensitization.
> - Ensure the tiny gold U.FL coaxial antenna connector is firmly clicked into the module and immobilized with tape so scooter vibrations cannot wiggle it loose.

## Raspberry Pi OS & Interfaces Setup
1. Enable I2C, UART, and Camera in /boot/firmware/config.txt.

2. Disable Linux serial console to free UART for GPS:
```bash
sudo bash Code/Testing/setup_serial.sh
sudo reboot
```

## 3. Software Environment & Dependencies
```bash
# Create Python virtual environment
python3 -m venv --system-site-packages venv
source venv/bin/activate

# Install required packages
pip install smbus2 pyserial pynmea2 numpy scipy pandas pyyaml lightgbm matplotlib
sudo apt install -y rpicam-apps ffmpeg
```

## 4. Preflight & Data Collection (On the Scooter)
1. Preflight Hardware Check:
``` bash
python3 Code/DataCollector/sensor_logger.py --preflight
```
2. Record a Ride:
```bash
python3 Code/DataCollector/sensor_logger.py --duration 300 --gps-lock-timeout 180
```
(Data is cleanly saved in `runs/run_<timestamp>/`).

## 5. Post-Ride Evaluation & Scoring (After the Ride)
1. Generate 1–10 Driving Score Report:
``` bash
python3 Code/ML/ride_report.py runs/run_<timestamp> --model sensor_model.pkl --no-proximity
```
View the generated scorecard:
``` bash
cat ml_outputs/10_reports/run_<timestamp>/report.md
```
2. Audit Clock Synchronization:
```bash
python3 Code/Testing/verify_sync.py runs/run_<timestamp>
```
3. Create Timing-Accurate Review Video:
```bash
python3 Code/DataCollector/create_review_video.py runs/run_<timestamp>
```