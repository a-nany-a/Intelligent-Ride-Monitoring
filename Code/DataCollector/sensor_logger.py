#!/usr/bin/env python3
"""Collect camera, GPS, and MPU-6500 data on one monotonic timebase.

Each run contains a camera stream and PTS file, raw GPS fixes, IMU samples,
and a manifest that maps them to a single ``time.monotonic_ns`` clock. Camera
PTS from rpicam-vid's ``timecode format v2`` are milliseconds from first frame.
"""

import argparse
import csv
import io
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

I2C_BUS, MPU_ADDRESS = 1, 0x68
GPS_PORT, GPS_BAUDRATE = "/dev/serial0", 9600
PWR_MGMT_1, ACCEL_XOUT_H = 0x6B, 0x3B
WHO_AM_I = 0x75
AX_OFFSET, AY_OFFSET, AZ_OFFSET = -0.0374140625, 0.02497607421875, 0.09960644531250007
GX_OFFSET, GY_OFFSET, GZ_OFFSET = 4.832687022900762, 1.3771603053435108, -1.0518167938931298


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Imu:
    def __init__(self):
        try:
            from smbus2 import SMBus
        except ImportError as error:
            raise RuntimeError("Install smbus2: python3 -m pip install smbus2") from error
        self.bus = SMBus(I2C_BUS)
        self.bus.write_byte_data(MPU_ADDRESS, PWR_MGMT_1, 0x00)
        time.sleep(0.1)

    def read(self):
        data = self.bus.read_i2c_block_data(MPU_ADDRESS, ACCEL_XOUT_H, 14)

        def signed(high, low):
            value = (high << 8) | low
            return value - 65536 if value >= 32768 else value

        ax, ay, az = (signed(data[i], data[i + 1]) for i in (0, 2, 4))
        gx, gy, gz = (signed(data[i], data[i + 1]) for i in (8, 10, 12))
        return (ax / 16384 - AX_OFFSET, ay / 16384 - AY_OFFSET,
                az / 16384 - AZ_OFFSET, gx / 131 - GX_OFFSET,
                gy / 131 - GY_OFFSET, gz / 131 - GZ_OFFSET)

    def identity(self):
        return self.bus.read_byte_data(MPU_ADDRESS, WHO_AM_I)

    def close(self):
        self.bus.close()


class Gps:
    """Read complete RMC messages without blocking the high-rate IMU loop."""
    def __init__(self, writer):
        try:
            import pynmea2
            import serial
        except ImportError as error:
            raise RuntimeError("Install pyserial and pynmea2: python3 -m pip install pyserial pynmea2") from error
        self.pynmea2 = pynmea2
        self.port = serial.Serial(GPS_PORT, baudrate=GPS_BAUDRATE, timeout=0)
        self.writer = writer
        self._buffer = bytearray()
        self.latest = dict(latitude="", longitude="", speed_knots="", course_deg="", status="NO_FIX", mono_ns=None)

    def drain(self, origin_ns=None):
        """Read buffered bytes and parse only complete, checksummed RMC lines.

        A GPS at 9600 baud sends a sentence over tens of milliseconds. With a
        non-blocking serial port, ``readline`` can return an incomplete prefix
        such as ``$GPRMC,10``. Accumulating bytes until ``\n`` prevents that
        prefix from being mistaken for a position fix.
        """
        available = self.port.in_waiting
        if available:
            self._buffer.extend(self.port.read(available))

        while b"\n" in self._buffer:
            raw_line, _, remaining = self._buffer.partition(b"\n")
            self._buffer = bytearray(remaining)
            arrival_ns = time.monotonic_ns()
            line = raw_line.decode("ascii", errors="replace").strip()
            if not line.startswith(("$GPRMC", "$GNRMC")):
                continue
            if not self._has_nmea_checksum(line):
                self._write_row(origin_ns, arrival_ns, "", "", "", "", "", "", "MALFORMED", line)
                continue
            try:
                msg = self.pynmea2.parse(line)
            except self.pynmea2.ParseError:
                self._write_row(origin_ns, arrival_ns, "", "", "", "", "", "", "MALFORMED", line)
                continue

            latitude, longitude = msg.latitude, msg.longitude
            has_valid_position = self._valid_position(latitude, longitude)
            status = "VALID" if msg.status == "A" and has_valid_position else "NO_FIX"
            self.latest = dict(latitude=latitude if status == "VALID" else "",
                               longitude=longitude if status == "VALID" else "",
                               speed_knots=msg.spd_over_grnd if status == "VALID" else "",
                               course_deg=msg.true_course if status == "VALID" else "",
                               status=status, mono_ns=arrival_ns if status == "VALID" else None)
            self._write_row(origin_ns, arrival_ns, msg.timestamp or "", msg.datestamp or "",
                            self.latest["latitude"], self.latest["longitude"],
                            self.latest["speed_knots"], self.latest["course_deg"], status, line)

        # Protect against an unplugged/noisy serial device that never emits a newline.
        if len(self._buffer) > 4096:
            self._buffer.clear()

    @staticmethod
    def _has_nmea_checksum(line):
        """Require the ``*HH`` checksum suffix mandated by NMEA 0183."""
        if "*" not in line:
            return False
        payload, checksum = line.rsplit("*", 1)
        if len(checksum) != 2:
            return False
        try:
            expected = int(checksum, 16)
        except ValueError:
            return False
        actual = 0
        for character in payload[1:]:
            actual ^= ord(character)
        return actual == expected

    @staticmethod
    def _valid_position(latitude, longitude):
        try:
            return -90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180
        except (TypeError, ValueError):
            return False

    def _write_row(self, origin_ns, arrival_ns, nmea_time, nmea_date, latitude, longitude,
                   speed, course, status, line):
        if origin_ns is not None:
            self.writer.writerow([arrival_ns, arrival_ns - origin_ns, utc_now(), nmea_time,
                                  nmea_date, latitude, longitude, speed, course, status, line])

    def snapshot(self, sample_ns):
        fix_ns = self.latest["mono_ns"]
        age_ms = "" if fix_ns is None else (sample_ns - fix_ns) / 1_000_000
        return (self.latest["latitude"], self.latest["longitude"],
                self.latest["speed_knots"], self.latest["course_deg"],
                self.latest["status"], age_ms)

    def close(self):
        self.port.close()


def parse_args():
    parser = argparse.ArgumentParser(description="Synchronized RPi camera, GPS, and MPU-6500 collector")
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--imu-rate", type=float, default=104)
    parser.add_argument("--camera-fps", type=float, default=30)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    parser.add_argument("--gps-lock-timeout", type=float, default=60,
                        help="seconds to wait for a valid GPS fix before recording (0 disables the check)")
    parser.add_argument("--sync-cue-delay", type=float, default=10,
                        help="seconds after capture start to make the visual/IMU sync marker (default: 10)")
    parser.add_argument("--preflight", action="store_true",
                        help="check camera, IMU, and GPS only; do not record a run")
    args = parser.parse_args()
    if min(args.duration, args.imu_rate, args.camera_fps) <= 0 or args.gps_lock_timeout < 0 or args.sync_cue_delay < 0:
        parser.error("duration and rates must be positive")
    return args


def start_camera(run_dir, args):
    binary = shutil.which("rpicam-vid")
    if binary is None:
        raise RuntimeError("rpicam-vid was not found. Install rpicam-apps first.")
    command = [binary, "--nopreview", "--codec", "h264", "--inline", "--width", str(args.width),
               "--height", str(args.height), "--framerate", str(args.camera_fps),
               "--timeout", str(round(args.duration * 1000)), "--save-pts", str(run_dir / "camera.pts"),
               "--output", str(run_dir / "camera.h264")]
    launch_ns = time.monotonic_ns()
    stderr_file = (run_dir / "camera.stderr.log").open("w")
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr_file), launch_ns, command, stderr_file


def wait_for_gps_fix(gps, timeout):
    """Wait without recording pre-run sentences, so every CSV row belongs to the run."""
    if timeout == 0:
        return
    deadline = time.monotonic() + timeout
    print(f"Waiting up to {timeout:g} seconds for a valid GPS fix...")
    while time.monotonic() < deadline:
        gps.drain()
        if gps.latest["status"] == "VALID":
            print("GPS fix acquired.")
            return
        time.sleep(0.05)
    raise RuntimeError("No valid GPS fix. Move outdoors or use --gps-lock-timeout 0 to override.")


def preflight(args):
    """Prove that all three interfaces can be opened before a real collection."""
    camera_binary = shutil.which("rpicam-hello")
    if camera_binary is None:
        raise RuntimeError("rpicam-hello was not found. Install rpicam-apps first.")
    result = subprocess.run([camera_binary, "--list-cameras"], capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RuntimeError(f"Camera check failed:\n{result.stderr.strip()}")
    imu = gps = None
    try:
        imu = Imu()
        print(f"IMU reachable: WHO_AM_I=0x{imu.identity():02X}; sample={imu.read()}")
        gps = Gps(csv.writer(io.StringIO()))
        wait_for_gps_fix(gps, args.gps_lock_timeout)
        print("Camera reachable:")
        print(result.stdout.strip())
        print("Preflight passed.")
    finally:
        if imu is not None: imu.close()
        if gps is not None: gps.close()


def main():
    args = parse_args()
    if args.preflight:
        preflight(args)
        return 0
    run_dir = args.output_dir / datetime.now().strftime("run_%Y%m%dT%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=False)
    imu = gps = camera = camera_stderr = None
    samples = 0
    sync_cue_announced = False
    try:
        with (run_dir / "imu.csv").open("w", newline="") as imu_file, (run_dir / "gps.csv").open("w", newline="") as gps_file:
            iw, gw = csv.writer(imu_file), csv.writer(gps_file)
            iw.writerow(["sample_mono_ns", "elapsed_ns", "utc_time", "ax_g", "ay_g", "az_g", "gx_deg_s", "gy_deg_s", "gz_deg_s", "gps_latitude", "gps_longitude", "gps_speed_knots", "gps_course_deg", "gps_status", "gps_fix_age_ms"])
            gw.writerow(["arrival_mono_ns", "elapsed_ns", "arrival_utc_time", "nmea_time_utc", "nmea_date", "latitude", "longitude", "speed_knots", "course_deg", "status", "raw_rmc"])
            imu, gps = Imu(), Gps(gw)
            wait_for_gps_fix(gps, args.gps_lock_timeout)
            camera, camera_launch_ns, camera_command, camera_stderr = start_camera(run_dir, args)
            origin_ns, origin_utc = time.monotonic_ns(), utc_now()
            end_ns = origin_ns + round(args.duration * 1_000_000_000)
            period_ns, next_ns = round(1_000_000_000 / args.imu_rate), origin_ns
            (run_dir / "manifest.json").write_text(json.dumps({
                "timebase": "monotonic_ns", "origin_mono_ns": origin_ns, "origin_utc": origin_utc,
                "camera_command_launch_mono_ns": camera_launch_ns,
                "camera_pts_units": "milliseconds relative to first encoded frame (rpicam timecode format v2)",
                "camera_command": camera_command, "duration_seconds": args.duration,
                "imu_rate_hz": args.imu_rate, "camera_fps": args.camera_fps,
                "sync_cue_mono_ns": origin_ns + round(args.sync_cue_delay * 1_000_000_000),
                "note": "GPS is asynchronous. imu.csv has the latest fix and its age; gps.csv records each fix arrival time. Make a sharp visual and IMU-visible marker at sync_cue_mono_ns to measure camera offset."
            }, indent=2) + "\n")
            print(f"Recording into {run_dir}. Press Ctrl+C to stop early.")
            while time.monotonic_ns() < end_ns:
                delay = next_ns - time.monotonic_ns()
                if delay > 0:
                    time.sleep(delay / 1_000_000_000)
                sample_ns = time.monotonic_ns()
                gps.drain(origin_ns)
                iw.writerow([sample_ns, sample_ns - origin_ns, utc_now(), *imu.read(), *gps.snapshot(sample_ns)])
                samples += 1
                if not sync_cue_announced and sample_ns >= origin_ns + round(args.sync_cue_delay * 1_000_000_000):
                    print("SYNC CUE: make one sharp tap/movement visible to the camera now.")
                    sync_cue_announced = True
                if camera.poll() is not None:
                    raise RuntimeError(f"Camera stopped unexpectedly (exit code {camera.returncode}); see camera.stderr.log")
                next_ns += period_ns
                if next_ns < sample_ns:
                    next_ns = sample_ns + period_ns
                if samples % max(1, round(args.imu_rate)) == 0:
                    imu_file.flush(); gps_file.flush()
                    print(f"IMU samples: {samples} | GPS: {gps.latest['status']}")
    except KeyboardInterrupt:
        print("Stopping collection...")
    finally:
        if camera is not None and camera.poll() is None:
            # rpicam-vid was given the same duration as the IMU loop. Give it a
            # short chance to flush camera.h264 and camera.pts naturally before
            # falling back to termination (for example after Ctrl+C).
            try:
                camera.wait(timeout=5)
            except subprocess.TimeoutExpired:
                camera.terminate()
                try:
                    camera.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    camera.kill()
        if camera_stderr is not None: camera_stderr.close()
        if imu is not None: imu.close()
        if gps is not None: gps.close()
    print(f"Saved {samples} IMU samples to {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
