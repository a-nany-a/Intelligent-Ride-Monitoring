#!/usr/bin/env python3
"""Synchronized Multi-Sensor Collector for Camera, GPS, and MPU-6500 IMU.

Collects high-rate IMU (104 Hz), asynchronous GPS telemetry, and camera video (30 FPS)
onto a single monotonic timebase (time.monotonic_ns()).

Outputs in each run directory:
  - camera.h264  : Hardware-encoded H.264 video stream
  - camera.pts   : Frame presentation timestamps (milliseconds relative to first frame)
  - camera_metadata.txt : Per-frame libcamera metadata incl. SensorTimestamp (CLOCK_MONOTONIC ns),
                          used by sync_processor.py to place every frame on the IMU clock exactly
  - imu.csv      : High-rate accelerometer & gyroscope samples fused with latest GPS state
  - gps.csv      : Raw NMEA sentence arrival log with monotonic timestamps
  - health.csv   : 1 Hz Raspberry Pi CPU temperature, clock and under-voltage/throttle flags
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
    from imu_driver import (ACCEL_RANGES, DEFAULT_ACCEL_RANGE_G, DEFAULT_DLPF_CFG, DEFAULT_GYRO_RANGE_DPS,
                            GYRO_DLPF, GYRO_RANGES, Imu, assess_calibration, load_calibration,
                            print_calibration_verdict)
    from sync_processor import generate_synchronized_dataset
    from system_health import (HOT_CPU_TEMP_C, HealthMonitor, UNDERVOLTAGE_NOW, describe_run_flags,
                               describe_throttled, read_cpu_temp_c, read_throttled)
except ImportError:
    from Code.DataCollector.gps_driver import GpsDriver
    from Code.DataCollector.imu_driver import (ACCEL_RANGES, DEFAULT_ACCEL_RANGE_G, DEFAULT_DLPF_CFG,
                                               DEFAULT_GYRO_RANGE_DPS, GYRO_DLPF, GYRO_RANGES, Imu,
                                               assess_calibration, load_calibration, print_calibration_verdict)
    from Code.DataCollector.sync_processor import generate_synchronized_dataset
    from Code.DataCollector.system_health import (HOT_CPU_TEMP_C, HealthMonitor, UNDERVOLTAGE_NOW,
                                                  describe_run_flags, describe_throttled, read_cpu_temp_c,
                                                  read_throttled)

# Sensor Defaults
GPS_PORT, GPS_BAUDRATE = "/dev/serial0", 9600


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def write_json_atomically(path: Path, payload: dict) -> None:
    """Replace a JSON file atomically so remote monitors never read a partial file."""
    temporary_path = path.with_name(f".{path.name}.tmp")
    temporary_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary_path, path)


def fmt_temp(temp_c) -> str:
    return f"{temp_c:.1f} C" if temp_c is not None else "? C"


def build_imu(args):
    """Create the IMU with calibration loaded from the JSON file produced on this sensor."""
    calibration, calibration_path = load_calibration(args.imu_calibration)
    imu = Imu(accel_range_g=args.accel_range, gyro_range_dps=args.gyro_range,
              dlpf_cfg=args.dlpf, calibration=calibration)
    return imu, calibration, calibration_path


def calibration_verdict(imu, calibration, calibration_path, runtime=None) -> dict:
    """SUCCESSFUL / UNSUCCESSFUL verdict for the loaded calibration (plus the start-of-run still capture)."""
    verdict = assess_calibration(calibration, calibration_path, imu.accel_range_g, imu.gyro_range_dps,
                                 imu.dlpf_cfg, runtime)
    verdict["file"] = str(calibration_path) if calibration_path else None
    return verdict


def rpicam_supports_metadata(binary: str) -> bool:
    """Older rpicam-apps builds lack --metadata; probe so the run never fails on an unknown flag."""
    try:
        result = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=10)
        return "--metadata" in (result.stdout + result.stderr)
    except Exception:
        return False


def start_camera_recording(run_dir: Path, args):
    """Launch rpicam-vid to record H.264 video and frame presentation timestamps."""
    binary = shutil.which("rpicam-vid")
    if binary is None:
        raise RuntimeError("rpicam-vid not found. Please install rpicam-apps: sudo apt install rpicam-apps")

    pts_path = run_dir / "camera.pts"
    video_path = run_dir / "camera.h264"
    stderr_path = run_dir / "camera.stderr.log"
    metadata_path = run_dir / "camera_metadata.txt"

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
    if rpicam_supports_metadata(binary):
        # Per-frame SensorTimestamp is on CLOCK_MONOTONIC, the same clock as time.monotonic_ns().
        command += ["--metadata", str(metadata_path), "--metadata-format", "txt"]
    else:
        print("[!] rpicam-vid has no --metadata option; frame timing will fall back to log-based estimation.")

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
    parser.add_argument("--imu-calibration", type=Path, default=None,
                        help="IMU calibration JSON from imu_calibrate.py (default: Code/DataCollector/imu_calibration.json)")
    parser.add_argument("--accel-range", type=int, default=DEFAULT_ACCEL_RANGE_G, choices=sorted(ACCEL_RANGES),
                        help=f"Accelerometer full scale in g (default: {DEFAULT_ACCEL_RANGE_G})")
    parser.add_argument("--gyro-range", type=int, default=DEFAULT_GYRO_RANGE_DPS, choices=sorted(GYRO_RANGES),
                        help=f"Gyroscope full scale in deg/s (default: {DEFAULT_GYRO_RANGE_DPS})")
    parser.add_argument("--dlpf", type=int, default=DEFAULT_DLPF_CFG, choices=sorted(GYRO_DLPF),
                        help=f"IMU digital low-pass filter setting (default: {DEFAULT_DLPF_CFG} = ~41 Hz)")
    parser.add_argument("--still-seconds", type=float, default=3.0,
                        help="Seconds to hold the vehicle still at start for gyro bias + mount orientation (0 disables)")
    parser.add_argument("--preflight", action="store_true", help="Verify sensor connectivity and exit")
    parser.add_argument("--live-model", action="store_true",
                        help="Run the event model live during the ride (Code/ML/live_ride.py) and save "
                             "report.md into the run folder when the ride ends")
    parser.add_argument("--live-wait", type=float, default=900.0,
                        help="Seconds to wait after recording for the final report (default: 900)")
    return parser.parse_args()


def start_live_model(run_dir: Path, status_path: Path):
    """Start Code/ML/live_ride.py next to the logger; it follows imu.csv and writes report.md."""
    script = Path(__file__).resolve().parents[1] / "ML" / "live_ride.py"
    log = (run_dir / "live_model.log").open("w")
    proc = subprocess.Popen([sys.executable, str(script), "--run-dir", str(Path(run_dir).resolve()),
                             "--status", str(Path(status_path).resolve())],
                            stdout=log, stderr=subprocess.STDOUT, cwd=str(script.parents[2]))   # repo root (config paths)
    print(f"[*] Live model started (pid {proc.pid}); log: {run_dir / 'live_model.log'}, report: {run_dir / 'report.md'}")
    return proc


def finish_live_model(proc, run_dir: Path, wait_s: float) -> None:
    if proc is None:
        return
    print(f"[*] Waiting for the live model to write the final report (up to {wait_s:.0f} s)...")
    try:
        proc.wait(timeout=wait_s)
        ok = (run_dir / "report.md").exists()
        print(f"[+] Ride report: {run_dir / 'report.md'}" if ok else "[!] Live model ended without a report; see live_model.log")
    except subprocess.TimeoutExpired:
        proc.terminate()
        print("[!] Live model did not finish in time; stopped it. See live_model.log")


def run_preflight(args):
    """Verify IMU, GPS, and Camera hardware connectivity."""
    print("==================================================")
    print(" Running Preflight Hardware Checks")
    print("==================================================")

    # 1. IMU Check
    print("[*] Checking MPU-6500 IMU on I2C bus 1...")
    try:
        imu, calibration, calibration_path = build_imu(args)
        sample = imu.read()
        print(f"    [+] IMU OK! {imu.config_summary()}")
        print(f"        Accel=({sample[0]:+.3f}, {sample[1]:+.3f}, {sample[2]:+.3f})g "
              f"|A|={sum(v * v for v in sample[:3]) ** 0.5:.3f}g (should be ~1.000 when still)")
        print_calibration_verdict(calibration_verdict(imu, calibration, calibration_path), indent="    ")
        imu.close()
    except Exception as e:
        print(f"    [!] IMU Check FAILED: {e}")

    # Raspberry Pi health (power bank under-voltage is the usual cause of sudden disconnects)
    cpu_temp, throttled = read_cpu_temp_c(), read_throttled()
    print(f"[*] Raspberry Pi health: CPU {fmt_temp(cpu_temp)} | throttle flags: {describe_throttled(throttled)}")
    if throttled is not None and throttled & UNDERVOLTAGE_NOW:
        print("    [!] UNDER-VOLTAGE NOW: the power bank / cable cannot supply enough current.")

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
    live_proc = None
    if args.live_model:
        try:
            live_proc = start_live_model(run_dir, status_path)
        except Exception as e:
            print(f"[!] Could not start the live model ({e}); recording continues without it.")

    stop_requested = False
    stop_signal = None
    original_signal_handlers = {}
    collection_error = None
    stopped_early = False
    synced_csv = None
    last_gps_snap = None
    cal_verdict = None
    health = None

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
        if cal_verdict is not None:
            payload["imu_calibration_status"] = cal_verdict["status"]
        if health is not None:
            payload["rpi_health"] = health.summary()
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
        imu, imu_calibration, imu_calibration_path = build_imu(args)
        print(f"[*] IMU initialized: {imu.config_summary()}")

        # Pi temperature / under-voltage logger (1 Hz, fsync'd so it survives a sudden power loss)
        health = HealthMonitor(run_dir / "health.csv")
        health.start()
        print(f"[*] Raspberry Pi health: CPU {fmt_temp(health.cpu_temp_c)} | {describe_throttled(health.throttled)}")

        # Per-run gyro bias (drifts with temperature) and mounting orientation (gravity vector).
        runtime_bias = None
        if args.still_seconds > 0:
            publish_status("stationary_capture")
            print(f"[*] Keep the vehicle COMPLETELY STILL (engine off) for {args.still_seconds:g}s...")
            runtime_bias = imu.estimate_runtime_bias(args.still_seconds)
            if runtime_bias["is_still"]:
                print(f"    [+] Gyro bias re-estimated: {runtime_bias['gyro_bias_dps']} deg/s | "
                      f"gravity {runtime_bias['gravity_vector_g']} g")
            else:
                print(f"    [!] Vehicle was moving (gyro std {runtime_bias['gyro_std_dps']} deg/s); "
                      "using calibration-file gyro bias instead.")
        cal_verdict = calibration_verdict(imu, imu_calibration, imu_calibration_path, runtime_bias)
        print_calibration_verdict(cal_verdict)
        publish_status("calibration_checked")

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
        health.origin_ns = origin_ns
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
            "camera_metadata_file": "camera_metadata.txt" if camera_cmd and "--metadata" in camera_cmd else None,
            "imu_config": imu.config_summary(),
            "imu_group_delay_ms": round(imu.group_delay_ms, 3),
            "imu_timestamp": "midpoint of the I2C register read",
            "imu_calibration": {
                "status": cal_verdict["status"],
                "problems": cal_verdict["problems"],
                "warnings": cal_verdict["warnings"],
                "max_residual_mg": cal_verdict["max_residual_mg"],
                "file": str(imu_calibration_path) if imu_calibration_path else None,
                "method": imu_calibration.method,
                "created_utc": imu_calibration.created_utc,
                "accel_bias_g": imu_calibration.accel_bias_g,
                "accel_scale": imu_calibration.accel_scale,
                "file_gyro_bias_dps": imu_calibration.gyro_bias_dps,
                "runtime": runtime_bias,
            },
            "system_health_file": "health.csv",
            "rpi_health_at_start": health.summary(),
            "note": "IMU samples are periodic on monotonic clock; GPS is logged with arrival times and snapshotted per IMU row.",
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

        # 6. Open IMU CSV and Start Main Collection Loop
        imu_csv_path = run_dir / "imu.csv"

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
                "imu_read_ok",
                "imu_temp_c", "rpi_cpu_temp_c", "rpi_throttled_hex",
            ])
            health.add_sync_file(imu_file)
            health.add_sync_file(gps_file)

            print(f"\n[*] Recording started! Duration: {args.duration:g}s. Press Ctrl+C to stop early.\n")
            publish_status("recording", elapsed_seconds=0.0)
            loop_start = time.perf_counter()

            while time.monotonic_ns() < end_ns and not stop_requested:
                # Precise delay pacing
                now_ns = time.monotonic_ns()
                delay_ns = next_sample_ns - now_ns
                if delay_ns > 0:
                    time.sleep(delay_ns / 1_000_000_000.0)

                # Read IMU; timestamp is the midpoint of the I2C transfer
                read_start_ns = time.monotonic_ns()
                ax, ay, az, gx, gy, gz = imu.read()
                sample_ns = (read_start_ns + time.monotonic_ns()) // 2
                elapsed_ns = sample_ns - origin_ns

                # Get latest GPS snapshot
                gps_snap = gps.snapshot(sample_ns)
                last_gps_snap = gps_snap
                lat_str = f"{gps_snap['latitude']:.6f}" if gps_snap['latitude'] is not None else ""
                lon_str = f"{gps_snap['longitude']:.6f}" if gps_snap['longitude'] is not None else ""
                alt_str = f"{gps_snap['altitude_m']:.1f}" if gps_snap['altitude_m'] is not None else ""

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
                    1 if imu.last_read_ok else 0,
                    f"{imu.last_temperature_c:.2f}" if imu.last_temperature_c == imu.last_temperature_c else "",
                    f"{health.cpu_temp_c:.1f}" if health.cpu_temp_c is not None else "",
                    f"0x{health.throttled:x}" if health.throttled is not None else "",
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
                    cam_info = "REC" if (camera_proc is not None and camera_proc.poll() is None) else ("OFF" if args.no_camera else "ERR")
                    print(f"Progress: {elapsed_s:5.1f}s / {args.duration:4.0f}s | IMU: {actual_rate:5.1f} Hz | GPS: {gps_info:24s} | Cam: {cam_info}")
                    print(f"    Accel (g)   : X={ax:+6.3f}  Y={ay:+6.3f}  Z={az:+6.3f}  |A|={(ax*ax + ay*ay + az*az) ** 0.5:5.3f}")
                    print(f"    Gyro (deg/s): X={gx:+7.2f}  Y={gy:+7.2f}  Z={gz:+7.2f}")
                    cpu_temp = health.cpu_temp_c
                    print(f"    Pi: CPU {fmt_temp(cpu_temp)} | {describe_throttled(health.throttled)}"
                          f" | IMU cal: {cal_verdict['status']}")
                    if health.throttled is not None and health.throttled & UNDERVOLTAGE_NOW:
                        print("    [!] UNDER-VOLTAGE: power bank/cable is sagging; the Pi may cut out.")
                    if cpu_temp is not None and cpu_temp >= HOT_CPU_TEMP_C:
                        print(f"    [!] CPU is HOT ({cpu_temp:.1f} C); the Pi is throttling or about to.")
                    publish_status(
                        "recording",
                        elapsed_seconds=round(elapsed_s, 3),
                        imu_rate_hz=round(actual_rate, 2),
                        camera_status=cam_info,
                        imu_latest={"accel_g": [round(ax, 4), round(ay, 4), round(az, 4)],
                                    "gyro_deg_s": [round(gx, 3), round(gy, 3), round(gz, 3)]},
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

        # Cleanup health monitor, IMU & GPS
        if health is not None:
            health.stop()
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

    if cal_verdict is not None:
        print()
        print_calibration_verdict(cal_verdict)
    if health is not None:
        print(f"[*] Raspberry Pi health: max CPU {fmt_temp(health.max_cpu_temp_c)} | "
              f"{describe_run_flags(health.throttled_seen)} | flags now: {describe_throttled(health.throttled)}")

    if collection_error:
        publish_status("failed", error=collection_error, synchronized_dataset=str(synced_csv) if synced_csv else None)
        print(f"\n[!] Collection failed after {samples_collected} IMU samples. Partial data is in: {run_dir}")
        finish_live_model(live_proc, run_dir, args.live_wait)
        return 1

    final_phase = "stopped" if stopped_early else "complete"
    publish_status(final_phase, synchronized_dataset=str(synced_csv) if synced_csv else None)
    finish_live_model(live_proc, run_dir, args.live_wait)
    if stopped_early:
        print(f"\n[+] Collection stopped safely. Saved {samples_collected} IMU samples, video, and synchronized dataset to: {run_dir}")
    else:
        print(f"\n[+] Collection complete! Saved {samples_collected} IMU samples, video, and synchronized dataset to: {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
