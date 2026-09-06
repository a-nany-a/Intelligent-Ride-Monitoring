# Two-Wheeler Multi-Sensor Setup, Data Collection & Live Inference

This guide explains how to set up the hardware, configure the Raspberry Pi serial interface (to resolve GPS "no fix" / serial contention), verify all sensors, record synchronized multi-modal datasets, and run live driving event recognition & decision judgement.

---

## 1. Hardware Pinout & Wiring

| Sensor / Module | Sensor Pin | Raspberry Pi 4/5 Pin | GPIO / Interface | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **MPU-6500 IMU** | VCC | Pin 1 (3.3V) | 3.3V Power | |
| | GND | Pin 9 (GND) | Ground | |
| | SCL | Pin 5 | GPIO 3 (I2C1 SCL) | Pull-up onboard |
| | SDA | Pin 3 | GPIO 2 (I2C1 SDA) | Address `0x68` |
| **GPS / GNSS Module** | VCC | **Pin 2 or 4 (5.0V)** | 5V Power | **Crucial:** NEO-6M has onboard 3.3V LDO. Connecting 5V ensures full active antenna power. |
| (e.g. NEO-6M / M8N) | GND | Pin 6 (GND) | Ground | |
| | TXD | Pin 10 | GPIO 15 (UART RXD0) | GPS sends data to Pi |
| | RXD | Pin 8 | GPIO 14 (UART TXD0) | Optional / Config |
| | PPS | (Optional) | GPIO / LED | Blinks at 1 Hz when 3D fix is acquired |
| **Camera Module 3** | CSI Ribbon | CSI Port | Camera Interface | Ensure ribbon cable is seated firmly |

> [!IMPORTANT]
> **GPS Antenna Placement:** The ceramic patch antenna must be facing **straight UP toward the open sky** (metallic ground plane on bottom, ceramic square on top) without metallic or carbon-fiber obstructions.

---

## 2. Software Installation & Serial Port Configuration

### Step 2.1: Install Dependencies
```bash
sudo apt update
sudo apt install -y python3-pip python3-smbus i2c-tools rpicam-apps
python3 -m pip install --user smbus2 pyserial pynmea2
```

### Step 2.2: Disable Linux Serial Console & Configure UART
By default, Raspberry Pi OS runs `serial-getty` on `/dev/serial0`, which intercepts UART bytes and corrupts GPS NMEA sentences (causing fragmented sentences like `$GPRMC,105` and persistent "NO FIX").

Run the automated setup script:
```bash
sudo bash Code/Testing/setup_serial.sh
sudo reboot
```

*(Alternatively via `sudo raspi-config` -> Interface Options -> Serial Port: Login Shell: **No**, Serial Hardware: **Yes**).*

---

## 3. Sensor Testing & Diagnostics

### 3.1 Verify IMU (I2C)
```bash
i2cdetect -y 1
# Should show 0x68 active on the grid

python3 Code/Testing/imu_calibrated.py
# Verify calibrated accelerometer (~1.0g on Z when level) and gyroscope (~0 deg/s when static)
```

### 3.2 GPS Hardware Diagnostics & Satellite Signal Monitor
Run the interactive diagnostic dashboard:
```bash
python3 Code/Testing/gps_diagnostic.py
```
This displays:
- Fix Status: `NO FIX` vs `VALID (3D Fix)`
- Satellites Tracked vs Satellites in View
- Live SNR Signal Bar Chart per Satellite (`PRN 01-32`)
- Latitude, Longitude, Altitude, Speed (km/h & knots), Heading, and HDOP precision
- System warnings if `serial-getty` is still intercepting the port.

### 3.3 Standalone GPS Logger
```bash
python3 Code/Testing/gps_logger.py
```

### 3.4 Verify Camera Module 3
```bash
bash Code/Testing/camera_test.sh
```

---

## 4. Synchronized Data Collection

`sensor_logger.py` logs the Camera, GPS, and MPU-6500 IMU simultaneously mapped to a single monotonic timebase (`time.monotonic_ns()`).

### Preflight Check
```bash
python3 Code/DataCollector/sensor_logger.py --preflight
```

### Record a Synchronized Run
```bash
# Record for 60 seconds (default):
python3 Code/DataCollector/sensor_logger.py --duration 60

# Record for 5 minutes with specific GPS timeout:
python3 Code/DataCollector/sensor_logger.py --duration 300 --gps-lock-timeout 90

# Record without waiting for GPS fix (e.g. testing indoors):
python3 Code/DataCollector/sensor_logger.py --duration 60 --gps-lock-timeout 0
```

### Output Files (inside `runs/run_<timestamp>/`)
1. `camera.h264`: Hardware-encoded H.264 video stream.
2. `camera.pts`: Frame presentation timestamps in milliseconds relative to the first video frame.
3. `imu.csv`: 104 Hz accelerometer & gyroscope samples fused with the latest GPS snapshot on the monotonic timebase.
4. `gps.csv`: Raw NMEA sentence arrival log with monotonic nanosecond timestamps.
5. `manifest.json`: Clock synchronization parameters and run metadata.

---

## 5. Live Event Recognition & Decision Judgement

`live_inference_engine.py` runs real-time multi-modal event detection and rider decision judgement.

### Live Mode (on Raspberry Pi with Hardware)
```bash
python3 Code/DataCollector/live_inference_engine.py --imu-rate 100
```
- Computes sliding window features (acceleration extrema, jerk, roll/lean rate, yaw rate, GPS speed dynamics).
- Detects events live:
  - `HARSH_BRAKING`
  - `RAPID_ACCELERATION`
  - `AGGRESSIVE_LEFT_TURN` / `AGGRESSIVE_RIGHT_TURN`
  - `SHARP_LANE_CHANGE`
  - `BUMP_OR_POTHOLE`
  - `OVERSPEEDING`
  - `NORMAL_CRUISING` / `IDLE_STOPPED`
- Assigns Decision Judgement: `SAFE` (Green), `CAUTION` (Yellow), `HAZARDOUS` (Red).
- Streams detected events to console and logs them to `runs/live_inference_<timestamp>/live_events.csv`.

### Offline Replay & Validation Mode
Test and validate the decision engine against previously recorded datasets:
```bash
python3 Code/DataCollector/live_inference_engine.py --replay-csv Code/DataCollector/sensor_data_20260903_150331.csv
python3 Code/DataCollector/live_inference_engine.py --replay-csv runs/run_20260903T162902/imu.csv
```
