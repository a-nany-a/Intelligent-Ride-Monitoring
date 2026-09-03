# Synchronized data collection

`sensor_logger.py` records the Raspberry Pi Camera Module 3, GPS, and MPU-6500 as one run. A run contains `camera.h264`, `camera.pts`, `imu.csv`, `gps.csv`, and `manifest.json`.

Enable I2C, the serial port, and the camera in `raspi-config`. Disable the serial login shell but keep serial hardware enabled. The defaults expect an MPU-6500 at I2C address `0x68` and GPS at `/dev/serial0` / 9600 baud.

```bash
--gps-lock-timeout 0
sudo apt update
sudo apt install -y python3-pip python3-smbus i2c-tools rpicam-apps
python3 -m pip install --user smbus2 pyserial pynmea2
i2cdetect -y 1
rpicam-hello --list-cameras
python3 Code/DataCollector/sensor_logger.py --preflight
python3 Code/DataCollector/sensor_logger.py --duration 300
```

The command writes a new `runs/run_<timestamp>/` folder. `*_mono_ns` values share the Pi monotonic clock. `camera.pts` is in **milliseconds** relative to the first encoded video frame (`timecode format v2`); `manifest.json` records the camera launch time on the same clock. GPS is slower and asynchronous, so align GPS with IMU using each `gps.csv` arrival time (and the NMEA UTC fields), not row number.

The collector waits for a valid GPS position before recording (up to 60 seconds by default), aborts if the camera stops, and stores camera stderr in the run folder. Use `--gps-lock-timeout 0` only when deliberately collecting without a GPS fix.

GPS input is buffered until a complete, checksum-validated NMEA RMC sentence arrives. A valid GPS row must contain a complete `raw_rmc` value ending in `*HH`, plus `status` set to `VALID`; partial strings such as `$GPRMC,10` are recorded as `MALFORMED` and are never used as coordinates.

At ten seconds after the start, the collector prints `SYNC CUE`. Make one short, sharp movement/tap that is visible in the camera and registered by the IMU. Locate that event in `camera.pts`/video and `imu.csv` after the run; it measures the remaining camera-startup offset. This validation step is required before treating the streams as aligned.

This is software synchronization: it creates a shared clock, raw streams, and a measurable alignment marker, but it is not a hardware trigger. Sub-frame or sub-millisecond alignment requires a shared hardware trigger or GPS PPS capture.
