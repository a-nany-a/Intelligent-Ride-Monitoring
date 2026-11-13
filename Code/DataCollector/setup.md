# Two-Wheeler Multi-Sensor Setup & Synchronized Data Collection

This guide explains how to set up the hardware, configure the Raspberry Pi serial interface (to resolve GPS "no fix" / serial contention), verify all sensors, and record synchronized multi-modal datasets.

---

## 1. Hardware Pinout & Wiring

| Sensor / Module | Sensor Pin | Raspberry Pi 4/5 Pin | GPIO / Interface | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **MPU-6500 IMU** | VCC | Pin 1 (3.3V) | 3.3V Power | |
| | GND | Pin 9 (GND) | Ground | |
| | SCL | Pin 5 | GPIO 3 (I2C1 SCL) | Pull-up onboard |
| | SDA | Pin 3 | GPIO 2 (I2C1 SDA) | Address `0x68` |
| **GPS / GNSS Module** | VCC | **Pin 2 or 4 (5.0V)** | 5V Power | **Crucial:** NEO-6M-0-001 breakout boards have an onboard 3.3V LDO. Connecting 5V ensures stable 3.3V to the u-blox chip and full bias power to the active antenna LNA. |
| **(u-blox NEO-6M-0-001)** | GND | Pin 6 (GND) | Ground | Common Ground |
| | TXD | Pin 10 | GPIO 15 (UART RXD0) | GPS transmits NMEA & UBX telemetry to Pi |
| | RXD | Pin 8 | GPIO 14 (UART TXD0) | **Crucial:** Pi transmits UBX commands (Automotive Model & Rate config) to GPS |
| | PPS | (Optional) | GPIO / LED | Blinks at 1 Hz when 3D fix is acquired |
| **Camera Module 3** | CSI Ribbon | CSI Port | Camera Interface | Ensure ribbon cable is seated firmly |

> [!IMPORTANT]
> **NEO-6M Antenna Placement & Scooter Hardening:**
> - The ceramic patch antenna must be facing **straight UP toward the open sky** (metallic ground plane on bottom, ceramic square on top).
> - Keep the GPS antenna at least **15–20 cm away** from the Raspberry Pi CPU/USB 3.0 ports and camera ribbon cable to prevent RF desensitization.
> - Ensure the tiny gold U.FL coaxial antenna connector is firmly clicked into the module and immobilized with tape so scooter vibrations cannot wiggle it loose.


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

### Step 2.3: Headless VNC setup for power-bank field collection

VNC is configured in Raspberry Pi OS; it does **not** require a change to the sensor code. Install the desktop edition of Raspberry Pi OS (VNC is not available on Raspberry Pi OS Lite), configure the Pi to join your phone hotspot or another trusted Wi-Fi network, and enable SSH during imaging as a fallback.

On current Raspberry Pi OS, enable the included WayVNC server:

```bash
sudo raspi-config
# Interface Options -> VNC -> Yes
```

Connect the laptop or phone and the Pi to the same hotspot, then use the Pi's hostname or its IP address with a VNC client. Find the IP with:

```bash
hostname -I
```

If the team specifically needs **RealVNC** rather than the built-in WayVNC server, select `Advanced Options -> Wayland -> X11` in `raspi-config`, reboot, then install `realvnc-vnc-server` as documented by RealVNC. Do not expose VNC port 5900 directly to the public internet; use only the hotspot/LAN or a VPN.

The collector now writes `status.json` inside each run directory once per second. It shows `waiting_for_gps`, `recording`, `stopping`, `complete`, or `failed`, plus GPS and camera health. This makes the state visible from VNC or over SSH without interrupting capture. A VNC window is for setup, preflight, and starting/stopping runs; do not operate a laptop or phone while riding.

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

### Power-bank workflow

1. Charge a power bank capable of a stable **5 V / 3 A minimum for Pi 4** (or **5 V / 5 A USB-C PD for Pi 5**) and use a short, good-quality USB-C cable.
2. Boot the Pi while stationary, connect over VNC/SSH, and run the preflight check.
3. Outdoors, start a bounded collection run (for example `--duration 300`) and confirm `status.json` reports `recording`.
4. Let the run finish or stop it with `Ctrl+C` / `systemctl stop`; wait for the `complete` or `stopped` status before unplugging the power bank. Never disconnect power to stop a capture because it can corrupt the video or CSV files.

For an optional boot/service deployment template, see [`../Deployment/sensor-collector.service.example`](../Deployment/sensor-collector.service.example). Replace its placeholders before installing it.

### Output Files (inside `runs/run_<timestamp>/`)
1. **`synchronized_dataset.csv`**: **Master AI-Ready Dataset**. Rows are frame-synchronized at 30 FPS, containing:
   - Video frame index (`frame_index`) and presentation timestamp (`frame_pts_ms`).
   - Monotonic nanoseconds (`timestamp_mono_ns`), elapsed seconds (`elapsed_s`), and UTC time.
   - Calibrated 3-axis accelerometer and gyroscope instantaneous readings (`ax_g`, `ay_g`, `az_g`, `gx_deg_s`, `gy_deg_s`, `gz_deg_s`) and magnitude vectors.
   - Inter-frame window statistical aggregations (`ax_window_mean`, `accel_window_p2p_g` for road bump/vibration detection).
   - Fused GPS telemetry (`gps_latitude`, `gps_longitude`, `gps_speed_kmh`, `gps_course_deg`, `gps_status`, `gps_sats_tracked`).
   - Synchronization error verification (`sync_error_ms` < 4.8 ms).
2. `imu.csv` / `imu_camera_synced.csv`: 104 Hz high-rate IMU dataset enriched with real-time matching `camera_frame_idx`.
3. `camera.h264`: Hardware-encoded H.264 video stream (1080p @ 30 FPS).
4. `camera.pts`: Hardware frame presentation timestamps (rpicam timecode v2).
5. `gps.csv`: Raw NMEA sentence arrival log with monotonic nanosecond timestamps.
6. `manifest.json`: Unified clock synchronization parameters and run metadata.
7. `status.json`: Live/final run state, including collection phase, sample count, and latest GPS/camera health.

### Create a timing-correct 720p review video

Do this after a run has completed, on the Pi or on another machine with FFmpeg installed:

```bash
python3 Code/DataCollector/create_review_video.py runs/run_<timestamp>
```

This writes `review_720p.mkv` in that run directory. It reads, but never changes,
`camera.h264` and `camera.pts`. The review file is variable-frame-rate: every
displayed frame is assigned the timestamp recorded in `camera.pts`, rather than
an assumed 30 or 60 FPS. Matroska stores packet timestamps on its 1 ms grid, so
the result is accurate to at most 0.5 ms of the original PTS—without cumulative
drift. If the raw video and PTS files do not contain exactly the same number of
frames, the command stops instead of producing a potentially misaligned video.
To replace only an existing review output, add `--overwrite`.

### 5. Multi-Modal Synchronization Verification & Post-Processing

#### Automated Synchronization Processing (on any run):
```bash
python3 Code/DataCollector/sync_processor.py runs/run_<timestamp>
```

#### Run Multi-Sensor Synchronization Audit:
```bash
python3 Code/Testing/verify_sync.py runs/run_<timestamp>
python3 Code/Testing/sync_and_camera_report.py runs/run_<timestamp>
```
