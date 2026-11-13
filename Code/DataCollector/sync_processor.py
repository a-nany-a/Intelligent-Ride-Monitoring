#!/usr/bin/env python3
"""Multi-Modal Synchronization Processor (v2) for Two-Wheeler Sensor & Video Data.

Places camera frames (Camera Module 3), IMU samples (MPU-6500) and GPS fixes (NEO-6M)
on one clock (CLOCK_MONOTONIC, the clock behind Python's time.monotonic_ns()) and writes
NEW files next to the raw data, never touching the original outputs:

  - synchronized_dataset_v2.csv : one row per camera frame, IMU interpolated to the frame time
  - imu_camera_synced_v2.csv    : one row per IMU sample (104 Hz) with interpolated GPS and
                                  the nearest camera frame
  - sync_report_v2.json         : how frame 0 was anchored, its error bound, and stream stats

How each stream gets a monotonic timestamp:
  IMU    : sample_mono_ns logged by sensor_logger.py, minus the on-chip filter group delay.
  Camera : (1) per-frame SensorTimestamp from camera_metadata.txt (exact, new runs), or
           (2) for older runs without metadata, an estimate of frame 0 (see estimate_frame0).
           Every later frame = frame 0 + its own PTS from camera.pts, so dropped frames are
           handled correctly.
           On the Pi, SensorTimestamp is the CSI-2 start-of-frame: the moment the FIRST row starts
           being read out, i.e. the END of that row's exposure. The sensor is rolling-shutter, so
           the row in the middle of the image is read out readout/2 later. With metadata, each frame
           is therefore placed at the exposure midpoint of the image centre:
               SensorTimestamp - ExposureTime/2 + readout/2
           (frame_mono_ns). The raw SensorTimestamp is kept as sensor_timestamp_ns.
  GPS    : NMEA arrival time minus the measured receiver->Pi latency (arrival UTC - fix UTC),
           then linearly interpolated between 1 Hz fixes.

Vehicle axes (the IMU is remounted every day, so its angle differs run to run):
  The sensor's axes are rotated onto the scooter's axes separately for EVERY run:
    up      : mean acceleration while riding. A two-wheeler leans into turns and its speeding up and
              braking cancel out, so over a ride the mean points along the scooter's upright axis.
              (A still capture is NOT used when riding data exists: parked on a side stand the
              scooter leans ~10-15 deg, which would tilt every column.) Short runs fall back to the
              start-of-run still capture (manifest.json), then to stationary moments.
    forward : a two-wheeler leans into turns, so its smoothed (1 s) horizontal acceleration is almost
              entirely along its length: the main axis of that acceleration while moving is the
              forward/backward line. Which end is forward comes from matching it to GPS speed changes
              (the receiver's speed lags ~1 s, so the best lag up to 2 s is used).
  Columns (ISO 8855: x forward, y left, z up): acc_fwd_g, acc_lat_g (+ = left), acc_up_g
  (gravity removed, 0 at rest), gyro_roll_dps, gyro_pitch_dps, gyro_yaw_dps (+ = turning left),
  and lean_est_deg = atan(speed * yaw rate / g) (+ = leaning left). If the forward direction
  cannot be found (no GPS / too little speeding up and braking), only the up/yaw/lean columns are filled.

Usage:
  python3 Code/DataCollector/sync_processor.py runs/run_<timestamp>   # one run
  python3 Code/DataCollector/sync_processor.py --all runs             # every run
"""

import argparse
import csv
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

OUT_FRAMES = "synchronized_dataset_v2.csv"
OUT_IMU = "imu_camera_synced_v2.csv"
OUT_REPORT = "sync_report_v2.json"

# Older runs have no per-frame sensor timestamps. Measured on the October runs that were
# stopped with Ctrl+C (camera and logger receive SIGINT together, so the last frame and the
# last IMU sample coincide): frame 0 arrives 0.74-0.94 s (median ~0.77 s) after libcamera
# logs "Selected sensor format". The previous code assumed 0.066 s.
LOG_TO_FRAME0_S = 0.77
LOG_ANCHOR_UNCERTAINTY_S = 0.20
# The end-of-run anchor is trusted only if it agrees with the log anchor within this window.
END_ANCHOR_AGREEMENT_S = 0.35
END_ANCHOR_UNCERTAINTY_S = 0.10

# Median receiver->Pi latency measured on runs where the Pi clock was NTP-synced (0.10-0.26 s).
GPS_DEFAULT_LATENCY_S = 0.15
GPS_MAX_FIX_GAP_S = 2.5
# Vehicle-axes estimate: moving = GPS speed above this; the forward axis needs enough riding, a clear
# main acceleration axis (variance ratio), and a GPS speed-change correlation to tell front from back.
VF_MOVING_KMH = 5.0
VF_MIN_MOVING_S = 30.0
VF_MIN_ANISOTROPY = 2.0
VF_MIN_SIGN_INTERVALS = 20
VF_MIN_SIGN_CORRELATION = 0.25
STANDARD_GRAVITY = 9.80665
# Frames falling inside an IMU logging stall (gap > 3 sample periods) get no interpolated IMU values.
IMU_MAX_BRACKET_MS = 30.0


# ----------------------------------------------------------------------------- loading

def load_manifest(run_dir: Path) -> dict:
    try:
        return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_imu(run_dir: Path) -> Optional[Dict[str, np.ndarray]]:
    """Read imu.csv, skipping truncated rows; returns column arrays or None if unusable."""
    path = run_dir / "imu.csv"
    if not path.exists():
        return None
    cols = {k: [] for k in ("t", "ax", "ay", "az", "gx", "gy", "gz", "ok", "imu_temp", "cpu_temp")}
    utc, throttled = [], []
    with path.open(newline="", encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f):
            try:
                values = [int(row["sample_mono_ns"])] + [float(row[k]) for k in
                          ("ax_g", "ay_g", "az_g", "gx_deg_s", "gy_deg_s", "gz_deg_s")]
            except (KeyError, TypeError, ValueError):
                continue
            for key, value in zip(("t", "ax", "ay", "az", "gx", "gy", "gz"), values):
                cols[key].append(value)
            cols["ok"].append(int(row.get("imu_read_ok") or 1))
            # Columns added for Pi health logging; absent (NaN / "") in older runs.
            cols["imu_temp"].append(to_float(row.get("imu_temp_c")))
            cols["cpu_temp"].append(to_float(row.get("rpi_cpu_temp_c")))
            throttled.append(row.get("rpi_throttled_hex") or "")
            utc.append(row.get("utc_time", ""))
    if len(cols["t"]) < 10:
        return None
    data = {k: np.asarray(v, dtype=np.int64 if k in ("t", "ok") else np.float64) for k, v in cols.items()}
    data["utc"] = np.asarray(utc, dtype=object)
    data["throttled"] = np.asarray(throttled, dtype=object)
    return data


def to_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def load_health(run_dir: Path) -> Optional[dict]:
    """Summary of health.csv (1 Hz Pi CPU temperature and throttle flags) if the run has one."""
    path = run_dir / "health.csv"
    if not path.exists():
        return None
    temps, under_voltage, throttled = [], 0, 0
    with path.open(newline="", encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f):
            temp = to_float(row.get("cpu_temp_c"))
            if math.isfinite(temp):
                temps.append(temp)
            under_voltage += row.get("under_voltage_now") == "1"
            throttled += row.get("throttled_now") == "1"
    return {
        "samples": len(temps),
        "cpu_temp_start_c": temps[0] if temps else None,
        "cpu_temp_max_c": max(temps) if temps else None,
        "cpu_temp_end_c": temps[-1] if temps else None,
        "seconds_under_voltage": under_voltage,
        "seconds_throttled": throttled,
    }


def load_pts(run_dir: Path) -> np.ndarray:
    path = run_dir / "camera.pts"
    if not path.exists():
        return np.empty(0)
    values = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                values.append(float(line))
            except ValueError:
                pass
    return np.asarray(values)


def load_sensor_timestamps(run_dir: Path) -> Tuple[np.ndarray, np.ndarray]:
    """Parse rpicam-vid --metadata txt output: one block of Key=Value lines per frame.

    Blocks are normally separated by blank lines; a repeated key also starts a new block, so the
    parser does not depend on the exact separator. Returns (SensorTimestamp ns, ExposureTime us).
    """
    path = run_dir / "camera_metadata.txt"
    if not path.exists():
        return np.empty(0, dtype=np.int64), np.empty(0)
    stamps, exposures = [], []
    stamp, exposure = None, float("nan")

    def close_block():
        nonlocal stamp, exposure
        if stamp is not None:
            stamps.append(stamp)
            exposures.append(exposure)
        stamp, exposure = None, float("nan")

    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        try:
            if not line:
                close_block()
            elif line.startswith("SensorTimestamp="):
                if stamp is not None:
                    close_block()
                stamp = int(line.split("=", 1)[1])
            elif line.startswith("ExposureTime="):
                exposure = float(line.split("=", 1)[1])
        except ValueError:
            continue  # truncated last line after a power cut
    close_block()
    stamps, exposures = np.asarray(stamps, dtype=np.int64), np.asarray(exposures)
    # A power cut can leave a half-written final number; keep only the strictly increasing prefix.
    bad = np.nonzero(np.diff(stamps) <= 0)[0]
    if len(bad):
        stamps, exposures = stamps[:bad[0] + 1], exposures[:bad[0] + 1]
    return stamps, exposures


def sensor_readout_ms(run_dir: Path) -> Optional[float]:
    """Rolling-shutter readout time (first to last row) of the sensor mode libcamera selected.

    Estimated as one frame period at the mode's maximum frame rate, both read from camera.stderr.log
    (e.g. 'SRGGB10_CSI2P,2304x1296/56.0255' -> 17.8 ms). This includes the minimum vertical blanking,
    so it overestimates readout by ~4% (< 1 ms).
    """
    path = run_dir / "camera.stderr.log"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="ignore")
    selected = re.search(r"Selected sensor format: (\d+x\d+)", text)
    if not selected:
        return None
    mode = re.search(r"," + re.escape(selected.group(1)) + r"/([0-9.]+)", text)
    return 1000.0 / float(mode.group(1)) if mode else None


def libcamera_config_time_ns(run_dir: Path) -> Optional[int]:
    """Monotonic time of libcamera's 'Selected sensor format' log line (libcamera logs CLOCK_MONOTONIC)."""
    path = run_dir / "camera.stderr.log"
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^\[(\d+):(\d+):(\d+)\.(\d+)\].*Selected sensor format", line)
        if m:
            frac = m.group(4).ljust(9, "0")[:9]
            return ((int(m.group(1)) * 60 + int(m.group(2))) * 60 + int(m.group(3))) * 1_000_000_000 + int(frac)
    return None


def camera_stopped_by_sigint(run_dir: Path) -> bool:
    path = run_dir / "camera.stderr.log"
    return path.exists() and "Received signal 2" in path.read_text(encoding="utf-8", errors="ignore")


def load_gps_fixes(run_dir: Path) -> Tuple[Dict[str, np.ndarray], dict]:
    """Valid RMC fixes with an estimated fix-epoch monotonic time."""
    path = run_dir / "gps.csv"
    info = {"fixes": 0, "latency_source": None, "latency_median_ms": None}
    rows = []
    if path.exists():
        with path.open(newline="", encoding="utf-8", errors="ignore") as f:
            for row in csv.DictReader(f):
                if row.get("status") != "VALID":
                    continue
                try:
                    rows.append((int(row["arrival_mono_ns"]), row.get("arrival_utc_time", ""),
                                 row.get("nmea_time_utc", ""), row.get("nmea_date", ""),
                                 float(row["latitude"]), float(row["longitude"]),
                                 float(row["speed_kmh"]), float(row["course_deg"])))
                except (KeyError, TypeError, ValueError):
                    continue
    if not rows:
        return {}, info

    latencies = []
    for arrival_ns, arrival_utc, nmea_time, nmea_date, *_ in rows:
        try:
            arrival = datetime.fromisoformat(arrival_utc)
            fix = datetime.strptime(nmea_date + nmea_time.split(".")[0], "%d%m%y%H%M%S").replace(tzinfo=timezone.utc)
            fix_fraction = float("0." + nmea_time.split(".")[1]) if "." in nmea_time else 0.0
            latencies.append((arrival - fix).total_seconds() - fix_fraction)
        except (ValueError, IndexError):
            latencies.append(float("nan"))
    latencies = np.asarray(latencies)
    median = float(np.nanmedian(latencies)) if np.isfinite(latencies).any() else float("nan")
    if 0.0 < median < 1.0:
        # Pi clock is NTP-synced: use each sentence's own latency (clipped to a sane range).
        lat = np.where(np.isfinite(latencies), np.clip(latencies, 0.0, 1.0), median)
        info["latency_source"] = "measured_per_fix (arrival_utc - nmea_utc)"
    else:
        lat = np.full(len(rows), GPS_DEFAULT_LATENCY_S)
        median = GPS_DEFAULT_LATENCY_S
        info["latency_source"] = "default (Pi clock not synced)"
    info["latency_median_ms"] = round(median * 1000, 1)

    arr = np.asarray([r[0] for r in rows], dtype=np.int64)
    fixes = {
        "t": arr - (lat * 1e9).astype(np.int64),
        "lat": np.asarray([r[4] for r in rows]),
        "lon": np.asarray([r[5] for r in rows]),
        "speed": np.asarray([r[6] for r in rows]),
        "course": np.asarray([r[7] for r in rows]),
    }
    order = np.argsort(fixes["t"])
    fixes = {k: v[order] for k, v in fixes.items()}
    info["fixes"] = len(rows)
    return fixes, info


# ----------------------------------------------------------------------------- timing

def estimate_frame0(run_dir: Path, manifest: dict, pts_ms: np.ndarray, imu_t: np.ndarray) -> dict:
    """Return frame-0 monotonic time, method, and uncertainty for runs without sensor metadata."""
    config_ns = libcamera_config_time_ns(run_dir)
    log_anchor = config_ns + int(LOG_TO_FRAME0_S * 1e9) if config_ns is not None else None
    end_anchor = int(imu_t[-1] - pts_ms[-1] * 1e6) if camera_stopped_by_sigint(run_dir) else None

    result = {"libcamera_config_mono_ns": config_ns, "log_anchor_mono_ns": log_anchor,
              "end_anchor_mono_ns": end_anchor}
    if end_anchor is not None and log_anchor is not None and abs(end_anchor - log_anchor) < END_ANCHOR_AGREEMENT_S * 1e9:
        result.update(frame0_mono_ns=end_anchor, method="end_of_run_sigint",
                      uncertainty_ms=END_ANCHOR_UNCERTAINTY_S * 1000)
    elif log_anchor is not None:
        result.update(frame0_mono_ns=log_anchor, method="libcamera_log_plus_measured_startup",
                      uncertainty_ms=LOG_ANCHOR_UNCERTAINTY_S * 1000)
    elif manifest.get("camera_command_launch_mono_ns"):
        result.update(frame0_mono_ns=int(manifest["camera_command_launch_mono_ns"]) + int(1.0e9),
                      method="camera_launch_plus_1s", uncertainty_ms=500.0)
    else:
        result.update(frame0_mono_ns=None, method="none", uncertainty_ms=None)
    return result


def frame_times(run_dir: Path, manifest: dict, pts_ms: np.ndarray,
                imu_t: np.ndarray) -> Tuple[Optional[np.ndarray], dict, Optional[np.ndarray]]:
    """(frame time used for sync, how it was obtained, raw SensorTimestamp per frame or None)."""
    if len(pts_ms) < 2 or np.any(np.diff(pts_ms) <= 0):
        return None, {"method": "invalid_camera_pts", "frames": int(len(pts_ms))}, None

    stamps, exposures = load_sensor_timestamps(run_dir)
    if len(stamps) > 0:
        readout_ms = sensor_readout_ms(run_dir)
        median_exposure_us = float(np.nanmedian(exposures)) if np.isfinite(exposures).any() else 0.0
        exposures = np.where(np.isfinite(exposures), exposures, median_exposure_us)
        common = {"frame_time_reference": "exposure midpoint of the image centre row",
                  "sensor_readout_ms": round(readout_ms, 3) if readout_ms is not None else None,
                  "median_exposure_ms": round(median_exposure_us / 1000, 3),
                  # readout estimate is within ~1 ms; without it the centre row could be off by half a readout
                  "uncertainty_ms": 1.0 if readout_ms is not None else 10.0}
        half_readout_ns = int((readout_ms or 0.0) * 1e6 / 2)
    if len(stamps) == len(pts_ms):
        centre = stamps - (exposures * 1e3 / 2).astype(np.int64) + half_readout_ns
        info = {"method": "sensor_timestamp_per_frame", "frame0_mono_ns": int(centre[0]),
                "frame0_sensor_timestamp_ns": int(stamps[0]), **common,
                "pts_vs_sensor_max_diff_ms": round(float(np.max(np.abs((stamps - stamps[0]) / 1e6 - pts_ms))), 3)}
        return centre.astype(np.int64), info, stamps.astype(np.int64)
    if len(stamps) > 0:
        # Counts disagree (e.g. a truncated metadata file): anchor frame 0, use PTS for the rest.
        frame0 = int(stamps[0] - median_exposure_us * 1e3 / 2) + half_readout_ns
        info = {"method": "sensor_timestamp_frame0_plus_pts", "frame0_mono_ns": frame0,
                "frame0_sensor_timestamp_ns": int(stamps[0]), **common,
                "note": f"metadata blocks ({len(stamps)}) != pts lines ({len(pts_ms)})"}
        raw = stamps[0] + (pts_ms * 1e6).astype(np.int64)
        return frame0 + (pts_ms * 1e6).astype(np.int64), info, raw

    info = estimate_frame0(run_dir, manifest, pts_ms, imu_t)
    if info["frame0_mono_ns"] is None:
        return None, info, None
    return info["frame0_mono_ns"] + (pts_ms * 1e6).astype(np.int64), info, None


def interpolate_gps(fixes: Dict[str, np.ndarray], t: np.ndarray) -> Dict[str, np.ndarray]:
    """Linear interpolation between fixes; NaN outside the fixed span or across gaps > GPS_MAX_FIX_GAP_S."""
    n = len(t)
    out = {k: np.full(n, np.nan) for k in ("lat", "lon", "speed", "course")}
    out["valid"] = np.zeros(n, dtype=np.int64)
    if not fixes or len(fixes["t"]) < 2:
        return out
    ft = fixes["t"].astype(np.float64)
    tf = t.astype(np.float64)
    right = np.searchsorted(ft, tf, side="right")
    inside = (right > 0) & (right < len(ft))
    gap_ok = np.zeros(n, dtype=bool)
    gap_ok[inside] = (ft[right[inside]] - ft[right[inside] - 1]) <= GPS_MAX_FIX_GAP_S * 1e9
    valid = inside & gap_ok
    for key in ("lat", "lon", "speed"):
        out[key][valid] = np.interp(tf[valid], ft, fixes[key])
    out["course"][valid] = fixes["course"][right[valid] - 1]  # heading: hold last fix (no wrap-around blending)
    out["valid"] = valid.astype(np.int64)
    return out


# ----------------------------------------------------------------------------- vehicle axes

def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v)


def estimate_vehicle_frame(imu: Dict[str, np.ndarray], imu_t: np.ndarray, fixes: Dict[str, np.ndarray],
                           manifest: dict) -> dict:
    """Up / forward / left unit vectors in sensor coordinates for this run (forward may be None)."""
    acc = np.column_stack([imu["ax"], imu["ay"], imu["az"]])
    gyro = np.column_stack([imu["gx"], imu["gy"], imu["gz"]])
    info: dict = {}

    speed = interpolate_gps(fixes, imu_t)["speed"]
    moving = speed > VF_MOVING_KMH
    moving_s = float(np.sum(moving)) / 104.0
    info["moving_seconds"] = round(moving_s, 1)

    runtime = (manifest.get("imu_calibration") or {}).get("runtime") or {}
    still_gravity = (np.asarray(runtime["gravity_vector_g"], dtype=np.float64)
                     if runtime.get("is_still") and runtime.get("gravity_vector_g") else None)
    if moving_s >= VF_MIN_MOVING_S:
        gravity = acc[moving].mean(axis=0)
        info["up_source"] = "mean_acceleration_while_riding"
        if still_gravity is not None:
            # How far the start-of-run pose (e.g. side stand) was from upright riding.
            info["start_pose_vs_riding_deg"] = round(math.degrees(math.acos(np.clip(
                _unit(still_gravity) @ _unit(gravity), -1, 1))), 1)
    elif still_gravity is not None:
        gravity = still_gravity
        info["up_source"] = "start_of_run_still_capture"
    else:
        still = (np.linalg.norm(gyro, axis=1) < 3.0) & ~(speed > 1.0)  # NaN speed (no GPS) counts as unknown
        if np.sum(still) >= 300:
            gravity = acc[still].mean(axis=0)
            info["up_source"] = f"stationary_samples_in_run ({int(np.sum(still))})"
        else:
            gravity = acc.mean(axis=0)
            info["up_source"] = "whole_run_mean (rough)"
    up = _unit(gravity)
    info["gravity_norm_g"] = round(float(np.linalg.norm(gravity)), 4)
    info["mount_tilt_from_sensor_z_deg"] = round(math.degrees(math.acos(np.clip(up[2], -1, 1))), 2)

    # Orthonormal horizontal basis.
    helper = np.eye(3)[int(np.argmin(np.abs(up)))]
    h1 = _unit(np.cross(up, helper))
    h2 = np.cross(up, h1)

    forward = None
    if moving_s < VF_MIN_MOVING_S:
        info["forward_rejected"] = (f"only {moving_s:.0f} s above {VF_MOVING_KMH:g} km/h with a GPS fix "
                                    f"(need {VF_MIN_MOVING_S:g} s)")
    else:
        # Main axis of the 1 s-smoothed horizontal acceleration while moving.
        kernel = np.ones(104) / 104
        x1, x2 = np.convolve(acc @ h1, kernel, "same"), np.convolve(acc @ h2, kernel, "same")
        horizontal = np.column_stack([x1[moving], x2[moving]])
        eigval, eigvec = np.linalg.eigh(np.cov((horizontal - horizontal.mean(axis=0)).T))
        anisotropy = float(eigval[1] / max(eigval[0], 1e-12))
        axis = _unit(eigvec[0, 1] * h1 + eigvec[1, 1] * h2)
        info["forward_anisotropy"] = round(anisotropy, 2)

        # Sign: correlate acceleration along the axis with GPS dv/dt over 2-fix windows, best lag 0-2 s.
        ft, fv = fixes["t"], fixes["speed"] / 3.6
        best = (0.0, 0.0, 0)
        for lag_s in np.arange(0.0, 2.01, 0.25):
            along, gps_acc = [], []
            for i in range(len(ft) - 2):
                dt = (ft[i + 2] - ft[i]) / 1e9
                if not 1.0 <= dt <= 3.0 or max(fv[i], fv[i + 2]) < 1.0:
                    continue
                lo, hi = np.searchsorted(imu_t, [ft[i] - lag_s * 1e9, ft[i + 2] - lag_s * 1e9])
                if hi - lo < 0.7 * dt * 100:
                    continue
                along.append(acc[lo:hi].mean(axis=0) @ axis)
                gps_acc.append((fv[i + 2] - fv[i]) / dt / STANDARD_GRAVITY)
            if len(along) >= VF_MIN_SIGN_INTERVALS and np.std(gps_acc) > 0:
                r = float(np.corrcoef(along, gps_acc)[0, 1])
                if abs(r) > abs(best[1]):
                    best = (float(lag_s), r, len(along))
        info.update(forward_sign_correlation=round(abs(best[1]), 3), gps_lag_s=best[0], gps_windows_used=best[2])
        if anisotropy < VF_MIN_ANISOTROPY:
            info["forward_rejected"] = (f"no clear main acceleration axis (ratio {anisotropy:.1f} < "
                                        f"{VF_MIN_ANISOTROPY:g}); ride with more speeding up / braking")
        elif abs(best[1]) < VF_MIN_SIGN_CORRELATION:
            info["forward_rejected"] = (f"forward/backward line found but GPS could not tell front from back "
                                        f"(correlation {abs(best[1]):.2f} < {VF_MIN_SIGN_CORRELATION})")
        else:
            forward = axis if best[1] > 0 else -axis

    info["method"] = "full (up + forward)" if forward is not None else "up only"
    info["up_in_sensor_axes"] = [round(float(v), 4) for v in up]
    info["forward_in_sensor_axes"] = [round(float(v), 4) for v in forward] if forward is not None else None
    return {"up": up, "forward": forward, "left": np.cross(up, forward) if forward is not None else None,
            "gravity_norm": float(np.linalg.norm(gravity)), "info": info}


def vehicle_columns(frame: dict, acc: np.ndarray, gyro: np.ndarray, speed_kmh: np.ndarray) -> Dict[str, np.ndarray]:
    """Rotate sensor-axis accel (g) and gyro (deg/s), shape (n, 3), onto the vehicle axes."""
    n = len(acc)
    nan = np.full(n, np.nan)
    up, fwd, left = frame["up"], frame["forward"], frame["left"]
    yaw = gyro @ up
    lean = np.degrees(np.arctan(speed_kmh / 3.6 * np.radians(yaw) / STANDARD_GRAVITY))  # NaN without GPS
    return {
        "acc_fwd_g": acc @ fwd if fwd is not None else nan,
        "acc_lat_g": acc @ left if left is not None else nan,
        "acc_up_g": acc @ up - frame["gravity_norm"],
        "gyro_roll_dps": gyro @ fwd if fwd is not None else nan,
        "gyro_pitch_dps": gyro @ left if left is not None else nan,
        "gyro_yaw_dps": yaw,
        "lean_est_deg": lean,
    }


VEHICLE_COLUMNS = ["acc_fwd_g", "acc_lat_g", "acc_up_g", "gyro_roll_dps", "gyro_pitch_dps", "gyro_yaw_dps",
                   "lean_est_deg"]
VEHICLE_DIGITS = [5, 5, 5, 3, 3, 3, 2]


# ----------------------------------------------------------------------------- output

def fmt(value: float, digits: int) -> str:
    return "" if value is None or not math.isfinite(value) else f"{value:.{digits}f}"


def generate_synchronized_dataset(run_dir: Path) -> Optional[Path]:
    """Write the v2 synchronized files for one run. Returns the per-frame CSV path (or IMU CSV without camera)."""
    run_dir = Path(run_dir).resolve()
    manifest = load_manifest(run_dir)
    imu = load_imu(run_dir)
    if imu is None:
        print(f"[!] {run_dir.name}: no usable imu.csv; skipped")
        return None
    if np.any(np.diff(imu["t"]) <= 0):
        print(f"[!] {run_dir.name}: IMU timestamps are not monotonic (clock reset / mixed runs); skipped")
        return None

    origin_ns = int(manifest.get("origin_mono_ns", imu["t"][0]))
    group_delay_ms = float(manifest.get("imu_group_delay_ms", 0.0))
    imu_t = imu["t"] - int(group_delay_ms * 1e6)  # time the motion actually happened
    channels = ("ax", "ay", "az", "gx", "gy", "gz")

    pts_ms = load_pts(run_dir)
    frames_t, timing, sensor_ts = (frame_times(run_dir, manifest, pts_ms, imu_t) if len(pts_ms)
                                   else (None, {"method": "no_camera"}, None))
    fixes, gps_info = load_gps_fixes(run_dir)

    video_file = "camera.mp4" if (run_dir / "camera.mp4").exists() else "camera.h264"
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "processor": "sync_processor.py v2",
        "camera_timing": timing,
        "imu": {
            "samples": int(len(imu_t)),
            "duration_s": round(float(imu_t[-1] - imu_t[0]) / 1e9, 3),
            "mean_period_ms": round(float(np.mean(np.diff(imu_t))) / 1e6, 4),
            "period_jitter_std_ms": round(float(np.std(np.diff(imu_t))) / 1e6, 4),
            "max_gap_ms": round(float(np.max(np.diff(imu_t))) / 1e6, 3),
            "stalls_over_30ms": int(np.sum(np.diff(imu_t) > IMU_MAX_BRACKET_MS * 1e6)),
            "group_delay_ms_removed": group_delay_ms,
            "failed_reads_held": int(np.sum(imu["ok"] == 0)),
        },
        "gps": gps_info,
        "imu_calibration": {k: manifest.get("imu_calibration", {}).get(k)
                            for k in ("status", "problems", "warnings", "max_residual_mg", "file")},
        "rpi_health": load_health(run_dir),
    }

    # ---- vehicle axes for this run (mount angle changes whenever the setup is re-attached)
    vframe = estimate_vehicle_frame(imu, imu_t, fixes, manifest)
    report["vehicle_frame"] = vframe["info"]

    # ---- per IMU sample file (104 Hz)
    gps_at_imu = interpolate_gps(fixes, imu_t)
    veh_imu = vehicle_columns(vframe, np.column_stack([imu[c] for c in ("ax", "ay", "az")]),
                              np.column_stack([imu[c] for c in ("gx", "gy", "gz")]), gps_at_imu["speed"])
    nearest_frame = np.full(len(imu_t), -1, dtype=np.int64)
    frame_offset_ms = np.full(len(imu_t), np.nan)
    if frames_t is not None:
        pos = np.clip(np.searchsorted(frames_t, imu_t), 1, len(frames_t) - 1)
        left_closer = (imu_t - frames_t[pos - 1]) < (frames_t[pos] - imu_t)
        idx = np.where(left_closer, pos - 1, pos)
        offset = (imu_t - frames_t[idx]) / 1e6
        half_frame_ms = float(np.median(np.diff(frames_t))) / 2e6
        in_video = (imu_t >= frames_t[0] - half_frame_ms * 1e6) & (imu_t <= frames_t[-1] + half_frame_ms * 1e6)
        nearest_frame[in_video] = idx[in_video]
        frame_offset_ms[in_video] = offset[in_video]

    imu_path = run_dir / OUT_IMU
    with imu_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sample_mono_ns", "motion_mono_ns", "elapsed_s", "utc_time",
                    "ax_g", "ay_g", "az_g", "gx_deg_s", "gy_deg_s", "gz_deg_s", "imu_read_ok",
                    "gps_latitude", "gps_longitude", "gps_speed_kmh", "gps_course_deg", "gps_valid",
                    "camera_frame_idx", "camera_video_time_s", "camera_frame_offset_ms",
                    "imu_temp_c", "rpi_cpu_temp_c", "rpi_throttled_hex", *VEHICLE_COLUMNS])
        for i in range(len(imu_t)):
            frame = int(nearest_frame[i])
            w.writerow([int(imu["t"][i]), int(imu_t[i]), f"{(imu_t[i] - origin_ns) / 1e9:.6f}", imu["utc"][i],
                        *(f"{imu[c][i]:.5f}" if c[0] == "a" else f"{imu[c][i]:.3f}" for c in channels),
                        int(imu["ok"][i]),
                        fmt(gps_at_imu["lat"][i], 7), fmt(gps_at_imu["lon"][i], 7),
                        fmt(gps_at_imu["speed"][i], 3), fmt(gps_at_imu["course"][i], 1), int(gps_at_imu["valid"][i]),
                        frame, f"{pts_ms[frame] / 1000:.3f}" if frame >= 0 else "",
                        fmt(frame_offset_ms[i], 3),
                        fmt(imu["imu_temp"][i], 2), fmt(imu["cpu_temp"][i], 1), imu["throttled"][i],
                        *(fmt(veh_imu[c][i], d) for c, d in zip(VEHICLE_COLUMNS, VEHICLE_DIGITS))])

    out_path = imu_path
    if frames_t is not None:
        # ---- per camera frame file (30 FPS): IMU linearly interpolated at the exact frame time
        interp = {c: np.interp(frames_t.astype(np.float64), imu_t.astype(np.float64), imu[c]) for c in channels}
        pos = np.clip(np.searchsorted(imu_t, frames_t), 1, len(imu_t) - 1)
        nearest_ms = np.minimum(np.abs(frames_t - imu_t[pos - 1]), np.abs(imu_t[pos] - frames_t)) / 1e6
        bracket_ms = (imu_t[pos] - imu_t[pos - 1]) / 1e6
        covered = (frames_t >= imu_t[0]) & (frames_t <= imu_t[-1]) & (bracket_ms <= IMU_MAX_BRACKET_MS)
        gps_at_frames = interpolate_gps(fixes, frames_t)
        veh_frames = vehicle_columns(vframe, np.column_stack([interp[c] for c in ("ax", "ay", "az")]),
                                     np.column_stack([interp[c] for c in ("gx", "gy", "gz")]), gps_at_frames["speed"])
        window_lo = np.searchsorted(imu_t, np.concatenate(([frames_t[0] - int(np.median(np.diff(frames_t)))], frames_t[:-1])), side="right")
        window_hi = np.searchsorted(imu_t, frames_t, side="right")

        out_path = run_dir / OUT_FRAMES
        with out_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["frame_index", "frame_pts_ms", "video_time_s", "frame_mono_ns", "elapsed_s", "video_file",
                        "imu_covered", "ax_g", "ay_g", "az_g", "accel_magnitude_g",
                        "gx_deg_s", "gy_deg_s", "gz_deg_s", "gyro_magnitude_deg_s",
                        "ax_window_mean", "ay_window_mean", "az_window_mean", "accel_window_p2p_g",
                        "gx_window_mean", "gy_window_mean", "gz_window_mean",
                        "gps_latitude", "gps_longitude", "gps_speed_kmh", "gps_course_deg", "gps_valid",
                        "nearest_imu_sample_ms", "imu_bracket_ms", "rpi_cpu_temp_c", "sensor_timestamp_ns",
                        *VEHICLE_COLUMNS])
            for k in range(len(frames_t)):
                base = [k, f"{pts_ms[k]:.3f}", f"{pts_ms[k] / 1000:.3f}", int(frames_t[k]),
                        f"{(frames_t[k] - origin_ns) / 1e9:.6f}", video_file, int(covered[k])]
                if covered[k]:
                    a = [interp[c][k] for c in ("ax", "ay", "az")]
                    g = [interp[c][k] for c in ("gx", "gy", "gz")]
                    lo, hi = window_lo[k], max(window_hi[k], window_lo[k] + 1)
                    win = {c: imu[c][lo:hi] for c in channels}
                    mags = np.sqrt(win["ax"] ** 2 + win["ay"] ** 2 + win["az"] ** 2)
                    imu_cols = [*(f"{v:.5f}" for v in a), f"{math.sqrt(sum(v * v for v in a)):.4f}",
                                *(f"{v:.3f}" for v in g), f"{math.sqrt(sum(v * v for v in g)):.3f}",
                                *(f"{np.mean(win[c]):.5f}" for c in ("ax", "ay", "az")),
                                f"{float(np.ptp(mags)):.4f}",
                                *(f"{np.mean(win[c]):.3f}" for c in ("gx", "gy", "gz")),
                                ]
                    nearest_cols = [f"{nearest_ms[k]:.3f}", f"{bracket_ms[k]:.3f}"]
                else:
                    imu_cols = [""] * 15
                    nearest_cols = ["", ""]
                gps_cols = [fmt(gps_at_frames["lat"][k], 7), fmt(gps_at_frames["lon"][k], 7),
                            fmt(gps_at_frames["speed"][k], 3), fmt(gps_at_frames["course"][k], 1),
                            int(gps_at_frames["valid"][k])]
                w.writerow(base + imu_cols + gps_cols + nearest_cols + [fmt(imu["cpu_temp"][pos[k]], 1),
                           int(sensor_ts[k]) if sensor_ts is not None else "",
                           *(fmt(veh_frames[c][k], d) if covered[k] else ""
                             for c, d in zip(VEHICLE_COLUMNS, VEHICLE_DIGITS))])

        frame_gaps = np.diff(pts_ms)
        nominal = float(np.median(frame_gaps))
        report["camera"] = {
            "frames": int(len(frames_t)),
            "video_span_s": round(float(pts_ms[-1]) / 1000, 3),
            "dropped_frames": int(np.sum(np.round(frame_gaps / nominal) - 1)),
            "frames_without_imu": int(np.sum(~covered)),
            "imu_max_bracket_ms": round(float(np.max(bracket_ms[covered])), 3) if covered.any() else None,
        }
        if manifest.get("sync_cue_mono_ns"):
            report["sync_cue_video_time_s"] = round((int(manifest["sync_cue_mono_ns"]) - int(frames_t[0])) / 1e9, 3)

        # Compare with the anchor used by the old processor (stored in manifest.json).
        old = manifest.get("camera_first_frame_mono_ns")
        if old:
            report["old_pipeline"] = {
                "old_frame0_mono_ns": int(old),
                "old_minus_new_frame0_s": round((int(old) - int(frames_t[0])) / 1e9, 3),
                "old_reported_max_error_ms": manifest.get("sync_max_error_ms"),
            }

    # Overall camera<->IMU error bound: frame anchor + IMU timestamping (+-0.5 ms) + interpolation (~0)
    if frames_t is not None and timing.get("uncertainty_ms") is not None:
        report["estimated_max_camera_imu_error_ms"] = round(timing["uncertainty_ms"] + 0.5, 2)
    (run_dir / OUT_REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"[+] {run_dir.name}: {timing.get('method')} | frames={len(frames_t) if frames_t is not None else 0} "
          f"| est. max cam-IMU error {report.get('estimated_max_camera_imu_error_ms', '-')} ms"
          + (f" | old anchor off by {report['old_pipeline']['old_minus_new_frame0_s']:+.3f} s" if "old_pipeline" in report else ""))
    calibration_status = report["imu_calibration"]["status"] or "not recorded (older run)"
    print(f"    IMU calibration: {calibration_status}"
          + "".join(f"\n      [X] {problem}" for problem in report["imu_calibration"]["problems"] or []))
    vf = report["vehicle_frame"]
    print(f"    Vehicle axes: {vf['method']} | tilt {vf['mount_tilt_from_sensor_z_deg']} deg, up from {vf['up_source']}"
          + (f" | forward fit r={vf['forward_fit_correlation']}" if vf.get("forward_in_sensor_axes") else "")
          + (f"\n      [!] forward axis not found: {vf['forward_rejected']}" if vf.get("forward_rejected") else ""))
    health = report["rpi_health"]
    if health and health["samples"]:
        print(f"    Pi CPU temp: start {health['cpu_temp_start_c']:.1f} C, max {health['cpu_temp_max_c']:.1f} C, "
              f"end {health['cpu_temp_end_c']:.1f} C | under-voltage {health['seconds_under_voltage']} s | "
              f"throttled {health['seconds_throttled']} s")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate v2 synchronized datasets")
    parser.add_argument("target", nargs="?", type=Path, help="Run directory (or runs folder with --all)")
    parser.add_argument("--all", action="store_true", help="Process every run_* folder inside target")
    args = parser.parse_args()

    if args.all:
        runs = sorted((args.target or Path("runs")).glob("run_*"))
        for run in runs:
            try:
                generate_synchronized_dataset(run)
            except Exception as error:
                print(f"[!] {run.name}: failed ({error})")
        return 0
    target = args.target
    if target is None:
        runs = sorted(Path("runs").glob("run_*"))
        if not runs:
            parser.print_usage()
            return 1
        target = runs[-1]
        print(f"[*] No run directory provided. Processing latest: {target}")
    return 0 if generate_synchronized_dataset(target) else 1


if __name__ == "__main__":
    sys.exit(main())
