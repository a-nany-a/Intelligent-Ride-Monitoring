#!/usr/bin/env python3
"""Synchronized Multi-Sensor Collector for Camera, GPS, and MPU-6500 IMU.

Collects high-rate IMU (104 Hz), asynchronous GPS telemetry, and camera video (30 FPS)
onto a single monotonic timebase (time.monotonic_ns()).

Outputs in each run directory:
  - camera.h264  : Hardware-encoded H.264 video stream
  - camera.pts   : Frame presentation timestamps (milliseconds relative to first frame)
  - imu.csv      : High-rate accelerometer & gyroscope samples fused with latest GPS state
  - gps.csv      : Raw NMEA sentence arrival log with monotonic timestamps
  - manifest.json: Metadata linking all streams to a shared monotonic clock
  - status.json  : Live collection state for remote monitoring and safe shutdown confirmation
"""

import argparse
import csv
import json
import os
import signal
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Add current folder to sys.path for local imports
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from gps_driver import GpsDriver
    from sync_processor import generate_synchronized_dataset
except ImportError:
    from Code.DataCollector.gps_driver import GpsDriver
    from Code.DataCollector.sync_processor import generate_synchronized_dataset

# Sensor Defaults
I2C_BUS, MPU_ADDRESS = 1, 0x68
GPS_PORT, GPS_BAUDRATE = "/dev/serial0", 9600
PWR_MGMT_1, ACCEL_XOUT_H = 0x6B, 0x3B
WHO_AM_I = 0x75

# IMU Calibration Offsets
AX_OFFSET, AY_OFFSET, AZ_OFFSET = -0.0374140625, 0.02497607421875, 0.09960644531250007
GX_OFFSET, GY_OFFSET, GZ_OFFSET = 4.832687022900762, 1.3771603053435108, -1.0518167938931298


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def write_json_atomically(path: Path, payload: dict) -> None:
    """Replace a JSON file atomically so remote monitors never read a partial file."""
    temporary_path = path.with_name(f".{path.name}.tmp")
    temporary_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary_path, path)


class Imu:
    """MPU-6500 / MPU-6050 I2C interface with calibrated physical units."""
    def __init__(self, bus_id=I2C_BUS, address=MPU_ADDRESS):
        try:
            from smbus2 import SMBus
        except ImportError as error:
            raise RuntimeError("Install smbus2: python3 -m pip install smbus2") from error

        self.bus_id = bus_id
        self.address = address
        self.bus = SMBus(bus_id)
        # Wake up MPU sensor (clear sleep bit in PWR_MGMT_1)
        self.bus.write_byte_data(self.address, PWR_MGMT_1, 0x00)
        time.sleep(0.1)
        self._last_reading = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        self._consecutive_errors = 0

    def identity(self) -> int:
        return self.bus.read_byte_data(self.address, WHO_AM_I)

    def read(self):
        """Read 14-byte block with automatic retry to survive transient I2C bus glitches."""
        data = None
        for attempt in range(3):
            try:
                data = self.bus.read_i2c_block_data(self.address, ACCEL_XOUT_H, 14)
                self._consecutive_errors = 0
                break
            except OSError:
                if attempt < 2:
                    time.sleep(0.0005)  # 500 us retry backoff
                else:
                    self._consecutive_errors += 1
                    if self._consecutive_errors > 25:
                        # Sensor is permanently unplugged/disconnected
                        raise
                    # Hold last known sample for transient glitch (preserves the run)
                    return self._last_reading

        def signed_16(high, low):
            val = (high << 8) | low
            return val - 65536 if val >= 32768 else val

        ax_raw = signed_16(data[0], data[1])
        ay_raw = signed_16(data[2], data[3])
        az_raw = signed_16(data[4], data[5])
        # data[6], data[7] is temperature
        gx_raw = signed_16(data[8], data[9])
        gy_raw = signed_16(data[10], data[11])
        gz_raw = signed_16(data[12], data[13])

        # Convert to g and deg/sec, apply calibration offsets
        ax = (ax_raw / 16384.0) - AX_OFFSET
        ay = (ay_raw / 16384.0) - AY_OFFSET
        az = (az_raw / 16384.0) - AZ_OFFSET

        gx = (gx_raw / 131.0) - GX_OFFSET
        gy = (gy_raw / 131.0) - GY_OFFSET
        gz = (gz_raw / 131.0) - GZ_OFFSET

        self._last_reading = (ax, ay, az, gx, gy, gz)
        return self._last_reading

    def close(self):
        try:
            self.bus.close()
        except Exception:
            pass


def start_camera_recording(run_dir: Path, args):
    """Launch rpicam-vid to record H.264 video and frame presentation timestamps."""
    binary = shutil.which("rpicam-vid")
    if binary is None:
        raise RuntimeError("rpicam-vid not found. Please install rpicam-apps: sudo apt install rpicam-apps")

    pts_path = run_dir / "camera.pts"
    video_path = run_dir / "camera.h264"
    stderr_path = run_dir / "camera.stderr.log"

    command = [
        binary,
        "--nopreview",
        "--codec", "h264",
        "--inline",
        "--width", str(args.width),
        "--height", str(args.height),
        "--framerate", str(args.camera_fps),
        "--timeout", str(round(args.duration * 1000)),
        "--save-pts", str(pts_path),
        "--output", str(video_path),
    ]

    launch_ns = time.monotonic_ns()
    stderr_file = stderr_path.open("w")
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr_file)
    return proc, launch_ns, command, stderr_file


def parse_args():
    parser = argparse.ArgumentParser(description="Synchronized RPi Camera Module 3, GPS, and MPU-6500 Collector")
    parser.add_argument("--duration", type=float, default=60.0, help="Run duration in seconds (default: 60)")
    parser.add_argument("--imu-rate", type=float, default=104.0, help="Target IMU sampling rate in Hz (default: 104)")
    parser.add_argument("--camera-fps", type=float, default=30.0, help="Camera framerate (default: 30)")
    parser.add_argument("--width", type=int, default=1920, help="Video width (default: 1920)")
    parser.add_argument("--height", type=int, default=1080, help="Video height (default: 1080)")
    parser.add_argument("--output-dir", type=Path, default=Path("runs"), help="Base output directory")
    parser.add_argument("--gps-port", type=str, default="/dev/serial0", help="GPS serial port (default: /dev/serial0)")
    parser.add_argument("--gps-baud", type=int, default=9600, help="GPS baud rate (default: 9600)")
    parser.add_argument("--gps-lock-timeout", type=float, default=120.0,
                        help="Seconds to wait for GPS fix before recording (default: 120, 0 disables the check)")
    parser.add_argument("--sync-cue-delay", type=float, default=10.0,
                        help="Seconds after start to prompt for camera/IMU sync tap (default: 10)")
    parser.add_argument("--status-file", type=Path, default=None,
                        help="Live JSON status path (default: <run-dir>/status.json)")
    parser.add_argument("--no-camera", action="store_true", help="Record IMU and GPS without camera")
    parser.add_argument("--preflight", action="store_true", help="Verify sensor connectivity and exit")
    return parser.parse_args()


def run_preflight(args):
    """Verify IMU, GPS, and Camera hardware connectivity."""
    print("==================================================")
    print(" Running Preflight Hardware Checks")
    print("==================================================")

    # 1. IMU Check
    print("[*] Checking MPU-6500 IMU on I2C bus 1...")
    try:
        imu = Imu()
        who = imu.identity()
        sample = imu.read()
        print(f"    [+] IMU OK! WHO_AM_I=0x{who:02X} | Accel=({sample[0]:+.2f}, {sample[1]:+.2f}, {sample[2]:+.2f})g")
        imu.close()
    except Exception as e:
        print(f"    [!] IMU Check FAILED: {e}")

    # 2. GPS Check
    print(f"[*] Checking GPS receiver on {args.gps_port} @ {args.gps_baud} baud...")
    try:
        gps = GpsDriver(port=args.gps_port, baudrate=args.gps_baud)
        gps.start()
        time.sleep(2.0)
        snap = gps.snapshot()
        print(f"    [+] GPS Port Opened! Sentences received: {snap['sentences_count']} | Status: {snap['status']} | Sats in view: {snap['sats_in_view']}")
        gps.stop()
    except Exception as e:
        print(f"    [!] GPS Check FAILED: {e}")

    # 3. Camera Check
    if not args.no_camera:
        print("[*] Checking Raspberry Pi Camera...")
        camera_bin = shutil.which("rpicam-hello")
        if camera_bin:
            res = subprocess.run([camera_bin, "--list-cameras"], capture_output=True, text=True, timeout=10)
            if res.returncode == 0 and "No cameras available" not in res.stdout:
                print(f"    [+] Camera OK!\n{res.stdout.strip()}")
            else:
                print(f"    [!] Camera list returned no cameras:\n{res.stdout}\n{res.stderr}")
        else:
            print("    [!] rpicam-hello not found. Install rpicam-apps.")

    print("==================================================")
    print(" Preflight complete.")


def main():
    args = parse_args()

    if args.preflight:
        run_preflight(args)
        return 0

    run_timestamp = datetime.now().strftime("run_%Y%m%dT%H%M%S")
    run_dir = args.output_dir / run_timestamp
    run_dir.mkdir(parents=True, exist_ok=False)
    status_path = args.status_file or (run_dir / "status.json")
    status_path.parent.mkdir(parents=True, exist_ok=True)

    stop_requested = False
    stop_signal = None
    original_signal_handlers = {}
    collection_error = None
    stopped_early = False
    synced_csv = None
    last_gps_snap = None

    def request_stop(signum, _frame):
        """Let the collection loop and finally block close files cleanly."""
        nonlocal stop_requested, stop_signal
        stop_requested = True
        stop_signal = signum

    def publish_status(phase: str, **extra) -> None:
        """Publish a lightweight, VNC/dashboard-friendly state snapshot."""
        payload = {
            "phase": phase,
            "updated_utc": utc_now_iso(),
            "run_directory": str(run_dir),
            "duration_seconds": args.duration,
            "samples_collected": samples_collected,
            "camera_enabled": not args.no_camera,
            "stop_requested": stop_requested,
        }
        if last_gps_snap is not None:
            payload["gps"] = {
                "status": last_gps_snap["status"],
                "satellites_tracked": last_gps_snap["sats_tracked"],
                "speed_kmh": last_gps_snap["speed_kmh"],
                "hdop": last_gps_snap["hdop"],
            }
        payload.update(extra)
        try:
            write_json_atomically(status_path, payload)
        except OSError as error:
            # A monitor must never be able to stop sensor capture by failing to write status.
            print(f"[!] Could not update status file {status_path}: {error}")

    print("==================================================")
    print(f" Synchronized Data Collection: {run_timestamp}")
    print(f" Target IMU Rate: {args.imu_rate} Hz | Video: {args.width}x{args.height} @ {args.camera_fps} FPS")
    print(f" Output Folder  : {run_dir}")
    print("==================================================")

    imu = None
    gps = None
    camera_proc = None
    camera_stderr = None
    sync_cue_announced = False
    samples_collected = 0

    for signum in (signal.SIGINT, signal.SIGTERM):
        original_signal_handlers[signum] = signal.signal(signum, request_stop)
    publish_status("initializing")

    try:
        # 1. Initialize IMU
        imu = Imu()
        who = imu.identity()
        print(f"[*] IMU initialized (WHO_AM_I=0x{who:02X})")

        # 2. Initialize GPS Writer and Driver
        gps_csv_path = run_dir / "gps.csv"
        gps_file = gps_csv_path.open("w", newline="")
        gw = csv.writer(gps_file)
        gw.writerow([
            "arrival_mono_ns",
            "elapsed_ns",
            "arrival_utc_time",
            "nmea_time_utc",
            "nmea_date",
            "latitude",
            "longitude",
            "altitude_m",
            "speed_kmh",
            "speed_knots",
            "course_deg",
            "sats_tracked",
            "hdop",
            "status",
            "raw_sentence",
        ])

        origin_ns_box = [None]

        def gps_sentence_callback(row_data):
            orig = origin_ns_box[0]
            arr_ns = row_data.get("arrival_mono_ns", time.monotonic_ns())
            elapsed = (arr_ns - orig) if orig is not None else 0
            lat = f"{row_data['latitude']:.6f}" if row_data.get("latitude") is not None else ""
            lon = f"{row_data['longitude']:.6f}" if row_data.get("longitude") is not None else ""
            gw.writerow([
                arr_ns,
                elapsed,
                utc_now_iso(),
                row_data.get("utc_time", ""),
                row_data.get("utc_date", ""),
                lat,
                lon,
                row_data.get("altitude_m", ""),
                f"{row_data.get('speed_kmh', 0.0):.2f}",
                f"{row_data.get('speed_knots', 0.0):.2f}",
                f"{row_data.get('course_deg', 0.0):.1f}",
                row_data.get("sats_tracked", 0),
                row_data.get("hdop", ""),
                row_data.get("status", "NO_FIX"),
                row_data.get("raw_sentence", ""),
            ])

        gps = GpsDriver(
            port=args.gps_port,
            baudrate=args.gps_baud,
            sentence_callback=gps_sentence_callback,
        )
        gps.start()

        # Wait for GPS fix if requested
        if args.gps_lock_timeout > 0:
            publish_status("waiting_for_gps")
            got_fix = gps.wait_for_fix(
                timeout_sec=args.gps_lock_timeout,
                print_progress=True,
                should_stop=lambda: stop_requested,
            )
            if not got_fix and not stop_requested:
                print(f"[!] Warning: No GPS fix within {args.gps_lock_timeout:g}s. Proceeding with recording (status will be NO_FIX).")
                print("    (To skip waiting next time, pass --gps-lock-timeout 0)")
            last_gps_snap = gps.snapshot()
            if stop_requested:
                raise KeyboardInterrupt

        # 3. Start Camera Recording
        camera_launch_ns = None
        camera_cmd = None
        if not args.no_camera:
            print("[*] Starting camera video capture...")
            camera_proc, camera_launch_ns, camera_cmd, camera_stderr = start_camera_recording(run_dir, args)

        # 4. Set Shared Timebase Origin
        origin_ns = time.monotonic_ns()
        origin_ns_box[0] = origin_ns
        origin_utc = utc_now_iso()
        end_ns = origin_ns + round(args.duration * 1_000_000_000)
        period_ns = round(1_000_000_000 / args.imu_rate)
        next_sample_ns = origin_ns

        # 5. Write Run Manifest
        manifest = {
            "timebase": "monotonic_ns",
            "origin_mono_ns": origin_ns,
            "origin_utc": origin_utc,
            "camera_command_launch_mono_ns": camera_launch_ns,
            "camera_pts_units": "milliseconds relative to first encoded frame (rpicam timecode format v2)",
            "camera_command": camera_cmd,
            "duration_seconds": args.duration,
            "imu_rate_hz": args.imu_rate,
            "camera_fps": args.camera_fps if not args.no_camera else 0,
            "sync_cue_mono_ns": origin_ns + round(args.sync_cue_delay * 1_000_000_000),
            "note": "IMU samples are periodic on monotonic clock; GPS is logged with arrival times and snapshotted per IMU row.",
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

        # 6. Open IMU CSV and Start Main Collection Loop
        imu_csv_path = run_dir / "imu.csv"
        pts_path = run_dir / "camera.pts"
        first_frame_mono_ns = None

        with imu_csv_path.open("w", newline="") as imu_file:
            iw = csv.writer(imu_file)
            iw.writerow([
                "sample_mono_ns",
                "elapsed_ns",
                "utc_time",
                "ax_g", "ay_g", "az_g",
                "gx_deg_s", "gy_deg_s", "gz_deg_s",
                "gps_latitude", "gps_longitude", "gps_altitude_m",
                "gps_speed_kmh", "gps_speed_knots", "gps_course_deg",
                "gps_status", "gps_sats_tracked", "gps_hdop", "gps_fix_age_ms",
                "camera_frame_idx", "camera_pts_ms", "camera_sync_delta_ms",
            ])

            print(f"\n[*] Recording started! Duration: {args.duration:g}s. Press Ctrl+C to stop early.\n")
            publish_status("recording", elapsed_seconds=0.0)
            loop_start = time.perf_counter()
            cam_frame_period_ms = 1000.0 / args.camera_fps if args.camera_fps > 0 else 33.333

            while time.monotonic_ns() < end_ns and not stop_requested:
                # Precise delay pacing
                now_ns = time.monotonic_ns()
                delay_ns = next_sample_ns - now_ns
                if delay_ns > 0:
                    time.sleep(delay_ns / 1_000_000_000.0)

                sample_ns = time.monotonic_ns()
                elapsed_ns = sample_ns - origin_ns

                # Detect first camera frame timestamp anchor
                if not args.no_camera and first_frame_mono_ns is None:
                    if pts_path.exists() and pts_path.stat().st_size > 22:
                        first_frame_mono_ns = sample_ns
                        manifest["camera_first_frame_mono_ns"] = first_frame_mono_ns
                        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

                # Read IMU
                ax, ay, az, gx, gy, gz = imu.read()

                # Get latest GPS snapshot
                gps_snap = gps.snapshot(sample_ns)
                last_gps_snap = gps_snap
                lat_str = f"{gps_snap['latitude']:.6f}" if gps_snap['latitude'] is not None else ""
                lon_str = f"{gps_snap['longitude']:.6f}" if gps_snap['longitude'] is not None else ""
                alt_str = f"{gps_snap['altitude_m']:.1f}" if gps_snap['altitude_m'] is not None else ""

                # Real-time Camera Frame Mapping
                if not args.no_camera and first_frame_mono_ns is not None:
                    elapsed_cam_ms = (sample_ns - first_frame_mono_ns) / 1_000_000.0
                    cam_idx = max(0, round(elapsed_cam_ms / cam_frame_period_ms))
                    cam_pts = cam_idx * cam_frame_period_ms
                    cam_delta = elapsed_cam_ms - cam_pts
                    cam_frame_str = str(cam_idx)
                    cam_pts_str = f"{cam_pts:.3f}"
                    cam_delta_str = f"{cam_delta:+.2f}"
                else:
                    cam_frame_str = "-1"
                    cam_pts_str = ""
                    cam_delta_str = "PRE_ROLL" if not args.no_camera else "OFF"

                # Write row
                iw.writerow([
                    sample_ns,
                    elapsed_ns,
                    utc_now_iso(),
                    f"{ax:.5f}", f"{ay:.5f}", f"{az:.5f}",
                    f"{gx:.3f}", f"{gy:.3f}", f"{gz:.3f}",
                    lat_str,
                    lon_str,
                    alt_str,
                    f"{gps_snap['speed_kmh']:.2f}",
                    f"{gps_snap['speed_knots']:.2f}",
                    f"{gps_snap['course_deg']:.1f}",
                    gps_snap["status"],
                    gps_snap["sats_tracked"],
                    gps_snap["hdop"] if gps_snap["hdop"] is not None else "",
                    f"{gps_snap['fix_age_ms']:.1f}" if isinstance(gps_snap['fix_age_ms'], float) else "",
                    cam_frame_str,
                    cam_pts_str,
                    cam_delta_str,
                ])
                samples_collected += 1

                # Visual / IMU Sync Cue Notification
                if not sync_cue_announced and sample_ns >= origin_ns + round(args.sync_cue_delay * 1_000_000_000):
                    print("\n" + "=" * 55)
                    print(" >>> SYNC CUE: Make one sharp tap/motion visible to camera now! <<<")
                    print("=" * 55 + "\n")
                    sync_cue_announced = True

                # Check camera health
                if camera_proc is not None and camera_proc.poll() is not None:
                    raise RuntimeError(f"Camera process terminated unexpectedly with code {camera_proc.returncode}. See camera.stderr.log")

                # Schedule next sample
                next_sample_ns += period_ns
                if next_sample_ns < sample_ns:
                    next_sample_ns = sample_ns + period_ns

                # Progress HUD every 1 second
                if samples_collected % max(1, round(args.imu_rate)) == 0:
                    imu_file.flush()
                    gps_file.flush()
                    elapsed_s = (sample_ns - origin_ns) / 1_000_000_000.0
                    actual_rate = samples_collected / (time.perf_counter() - loop_start)
                    gps_info = f"{gps_snap['status']} ({gps_snap['sats_tracked']} sats, {gps_snap['speed_kmh']:.1f} km/h)"
                    cam_info = f"REC (F#{cam_frame_str})" if (camera_proc is not None and camera_proc.poll() is None) else ("OFF" if args.no_camera else "ERR")
                    print(f"Progress: {elapsed_s:5.1f}s / {args.duration:4.0f}s | IMU: {actual_rate:5.1f} Hz | GPS: {gps_info:24s} | Cam: {cam_info}")
                    publish_status(
                        "recording",
                        elapsed_seconds=round(elapsed_s, 3),
                        imu_rate_hz=round(actual_rate, 2),
                        camera_status=cam_info,
                    )

            if stop_requested:
                stopped_early = True
                print("\n[*] Stop requested; finalizing the current run safely...")
                publish_status("stopping", signal=stop_signal)

    except KeyboardInterrupt:
        # Covers an interrupt received before the signal handler is installed.
        stopped_early = True
        print("\n[*] Stopping collection (interrupted by user)...")
    except Exception as e:
        collection_error = str(e)
        print(f"\n[!] Error during collection: {e}")
    finally:
        publish_status("finalizing", error=collection_error)
        # Cleanup Camera
        if camera_proc is not None and camera_proc.poll() is None:
            print("[*] Finalizing camera recording...")
            try:
                camera_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                camera_proc.terminate()
                try:
                    camera_proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    camera_proc.kill()
        if camera_stderr is not None:
            try: camera_stderr.close()
            except Exception: pass

        # Cleanup IMU & GPS
        if imu is not None:
            imu.close()
        if gps is not None:
            gps.stop()
        if 'gps_file' in locals() and not gps_file.closed:
            gps_file.close()

        # Generate Unified Synchronized Multimodal Dataset
        try:
            print("\n[*] Fusing Camera, IMU, and GPS into unified synchronized dataset...")
            synced_csv = generate_synchronized_dataset(run_dir)
            if synced_csv:
                print(f"[+] Master AI dataset created: {synced_csv}")
        except Exception as sync_err:
            print(f"[!] Warning: Could not generate synchronized dataset automatically: {sync_err}")

        for signum, previous_handler in original_signal_handlers.items():
            signal.signal(signum, previous_handler)

    if collection_error:
        publish_status("failed", error=collection_error, synchronized_dataset=str(synced_csv) if synced_csv else None)
        print(f"\n[!] Collection failed after {samples_collected} IMU samples. Partial data is in: {run_dir}")
        return 1

    final_phase = "stopped" if stopped_early else "complete"
    publish_status(final_phase, synchronized_dataset=str(synced_csv) if synced_csv else None)
    if stopped_early:
        print(f"\n[+] Collection stopped safely. Saved {samples_collected} IMU samples, video, and synchronized dataset to: {run_dir}")
    else:
        print(f"\n[+] Collection complete! Saved {samples_collected} IMU samples, video, and synchronized dataset to: {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
