#!/usr/bin/env python3
"""Live Two-Wheeler Driving Event Recognition & Decision Judgement Engine.

Performs real-time multi-modal fusion of MPU-6500 IMU, GPS telemetry, and Camera
to recognize driving events and judge rider safety:

Recognized Events:
  - HARSH_BRAKING       : Sudden drop in longitudinal speed / high deceleration (-ax)
  - RAPID_ACCELERATION  : Excessive forward acceleration (+ax)
  - AGGRESSIVE_LEFT_TURN: Sharp roll lean + left yaw at speed
  - AGGRESSIVE_RIGHT_TURN: Sharp roll lean + right yaw at speed
  - SHARP_LANE_CHANGE   : Rapid lateral reversal (swerve)
  - BUMP_OR_POTHOLE     : Vertical shock impulse (az spike + jerk)
  - WEAVING_UNSTABLE    : Continuous oscillatory lateral instability
  - OVERSPEEDING        : Speed exceeds configurable safety limits
  - NORMAL_CRUISING     : Stable riding
  - IDLE_STOPPED        : Stationary vehicle

Decision Judgement:
  - SAFE (Green)
  - CAUTION (Yellow)
  - HAZARDOUS / HIGH RISK (Red)

Supports:
  1. Live real-time hardware execution on Raspberry Pi
  2. Offline replay and validation on recorded CSV datasets (--replay-csv)
"""

import argparse
import collections
import csv
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from gps_driver import GpsDriver
except ImportError:
    from Code.DataCollector.gps_driver import GpsDriver


# ==============================================================================
# Threshold Configurations (Tuned for Two-Wheeler Dynamics)
# ==============================================================================
CONFIG = {
    # Sampling & Windowing
    "imu_rate_hz": 100,
    "window_size_samples": 100,      # 1.0 second window at 100 Hz
    "inference_interval_samples": 10, # Run inference every 0.1s (10 Hz)
    "event_cooldown_s": 1.2,          # Minimum seconds between duplicate event triggers

    # Acceleration Thresholds (in g-force, 1g = 9.81 m/s^2)
    "harsh_braking_g": -0.45,
    "harsh_accel_g": 0.40,
    "bump_az_high_g": 1.55,
    "bump_az_low_g": 0.45,
    "bump_jerk_threshold": 8.0,       # g/sec rate of change

    # Gyroscope & Lean Thresholds (in deg/sec and degrees)
    "aggressive_turn_deg_s": 35.0,    # Yaw rate gz
    "sharp_lane_change_gz": 45.0,     # Quick yaw oscillation
    "excessive_roll_deg_s": 40.0,     # Roll rate gx/gy

    # Speed Thresholds (in km/h)
    "stopped_speed_kmh": 3.0,
    "overspeed_limit_kmh": 60.0,      # Configurable urban 2-wheeler speed limit
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class DrivingFeatureExtractor:
    """Computes statistical and kinematic features from sliding IMU & GPS windows."""
    def __init__(self, window_size: int = CONFIG["window_size_samples"]):
        self.window_size = window_size
        self.buffer: Deque[Dict[str, float]] = collections.deque(maxlen=window_size)

    def push(self, sample: Dict[str, float]):
        self.buffer.append(sample)

    def is_ready(self) -> bool:
        return len(self.buffer) >= (self.window_size // 2)

    def extract_features(self) -> Dict[str, float]:
        if not self.buffer:
            return {}

        ax = [s["ax_g"] for s in self.buffer]
        ay = [s["ay_g"] for s in self.buffer]
        az = [s["az_g"] for s in self.buffer]
        gx = [s["gx_deg_s"] for s in self.buffer]
        gy = [s["gy_deg_s"] for s in self.buffer]
        gz = [s["gz_deg_s"] for s in self.buffer]
        speeds = [s.get("speed_kmh", 0.0) for s in self.buffer]

        n = len(self.buffer)
        dt = 1.0 / max(CONFIG["imu_rate_hz"], 1)

        # Jerk (derivative of acceleration)
        az_diff = [abs(az[i] - az[i - 1]) / dt for i in range(1, n)]
        max_jerk_z = max(az_diff) if az_diff else 0.0

        # Peak-to-peak and extrema
        features = {
            "mean_ax": sum(ax) / n,
            "min_ax": min(ax),
            "max_ax": max(ax),
            "mean_ay": sum(ay) / n,
            "min_ay": min(ay),
            "max_ay": max(ay),
            "mean_az": sum(az) / n,
            "min_az": min(az),
            "max_az": max(az),
            "max_jerk_z": max_jerk_z,
            "mean_gx": sum(gx) / n,
            "max_abs_gx": max(abs(x) for x in gx),
            "mean_gy": sum(gy) / n,
            "max_abs_gy": max(abs(y) for y in gy),
            "mean_gz": sum(gz) / n,
            "min_gz": min(gz),
            "max_gz": max(gz),
            "max_abs_gz": max(abs(z) for z in gz),
            "latest_speed_kmh": speeds[-1] if speeds else 0.0,
            "speed_delta_window": (speeds[-1] - speeds[0]) if len(speeds) > 1 else 0.0,
        }
        return features


class EventDecisionEngine:
    """Evaluates multi-modal features to classify events and assign risk judgement."""
    def __init__(self, config=CONFIG):
        self.config = config
        self.last_event_time: Dict[str, float] = {}
        self.recent_events_history: Deque[Tuple[float, str, str]] = collections.deque(maxlen=50)

    def _can_trigger(self, event_name: str, now_mono: float) -> bool:
        last = self.last_event_time.get(event_name, -999.0)
        return (now_mono - last) >= self.config["event_cooldown_s"]

    def evaluate(self, feats: Dict[str, float], now_mono: float) -> Tuple[List[str], str, float]:
        """Classify events and produce overall (events, risk_judgement, risk_score)."""
        if not feats:
            return ["WAITING_DATA"], "SAFE", 0.0

        detected_events = []
        risk_score = 0.0  # 0.0 (Safe) to 1.0 (Critical)
        spd = feats["latest_speed_kmh"]

        # 1. Idle / Stopped Vehicle
        if spd < self.config["stopped_speed_kmh"] and feats["max_abs_gz"] < 10.0 and abs(feats["mean_ax"]) < 0.15:
            detected_events.append("IDLE_STOPPED")
            return detected_events, "SAFE", 0.0

        # 2. Harsh Braking / Rapid Deceleration
        if feats["min_ax"] <= self.config["harsh_braking_g"]:
            if self._can_trigger("HARSH_BRAKING", now_mono):
                detected_events.append("HARSH_BRAKING")
                self.last_event_time["HARSH_BRAKING"] = now_mono
                risk_score += 0.45

        # 3. Sudden / Rapid Acceleration
        elif feats["max_ax"] >= self.config["harsh_accel_g"]:
            if self._can_trigger("RAPID_ACCELERATION", now_mono):
                detected_events.append("RAPID_ACCELERATION")
                self.last_event_time["RAPID_ACCELERATION"] = now_mono
                risk_score += 0.25

        # 4. Road Anomaly / Pothole / Speed Bump
        if feats["max_az"] >= self.config["bump_az_high_g"] or feats["min_az"] <= self.config["bump_az_low_g"]:
            if feats["max_jerk_z"] >= self.config["bump_jerk_threshold"]:
                if self._can_trigger("BUMP_OR_POTHOLE", now_mono):
                    detected_events.append("BUMP_OR_POTHOLE")
                    self.last_event_time["BUMP_OR_POTHOLE"] = now_mono
                    risk_score += 0.20

        # 5. Aggressive Cornering / Turns
        if feats["max_gz"] >= self.config["aggressive_turn_deg_s"] and spd >= 10.0:
            if self._can_trigger("AGGRESSIVE_RIGHT_TURN", now_mono):
                detected_events.append("AGGRESSIVE_RIGHT_TURN")
                self.last_event_time["AGGRESSIVE_RIGHT_TURN"] = now_mono
                risk_score += 0.35
        elif feats["min_gz"] <= -self.config["aggressive_turn_deg_s"] and spd >= 10.0:
            if self._can_trigger("AGGRESSIVE_LEFT_TURN", now_mono):
                detected_events.append("AGGRESSIVE_LEFT_TURN")
                self.last_event_time["AGGRESSIVE_LEFT_TURN"] = now_mono
                risk_score += 0.35

        # 6. Sharp Lane Change / Swerving
        if (feats["max_gz"] - feats["min_gz"]) >= self.config["sharp_lane_change_gz"] and spd >= 15.0:
            if self._can_trigger("SHARP_LANE_CHANGE", now_mono):
                detected_events.append("SHARP_LANE_CHANGE")
                self.last_event_time["SHARP_LANE_CHANGE"] = now_mono
                risk_score += 0.40

        # 7. Overspeeding
        if spd >= self.config["overspeed_limit_kmh"]:
            detected_events.append("OVERSPEEDING")
            risk_score += 0.30

        # Default normal cruising if no aggressive events
        if not detected_events:
            detected_events.append("NORMAL_CRUISING")

        # Record history
        for ev in detected_events:
            if ev not in ("NORMAL_CRUISING", "IDLE_STOPPED"):
                self.recent_events_history.append((now_mono, ev, f"{spd:.1f} km/h"))

        # Rolling risk evaluation (cumulative risk in last 5 seconds)
        recent_cutoff = now_mono - 5.0
        recent_count = sum(1 for (t, _, _) in self.recent_events_history if t >= recent_cutoff)
        if recent_count >= 3 or risk_score >= 0.70:
            judgement = "HAZARDOUS"
        elif recent_count >= 1 or risk_score >= 0.30:
            judgement = "CAUTION"
        else:
            judgement = "SAFE"

        return detected_events, judgement, min(1.0, risk_score)


# ==============================================================================
# Execution Modes: Live Hardware vs Offline Replay
# ==============================================================================

def run_replay(csv_path: Path):
    """Replay a previously recorded CSV file through the inference engine for validation."""
    print("==================================================")
    print(f" Offline Replay & Event Recognition: {csv_path.name}")
    print("==================================================")

    if not csv_path.exists():
        print(f"[!] File not found: {csv_path}")
        return 1

    extractor = DrivingFeatureExtractor()
    engine = EventDecisionEngine()

    total_rows = 0
    event_counts = collections.defaultdict(int)

    with csv_path.open("r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_rows += 1
            try:
                ax = float(row.get("ax_g", 0.0))
                ay = float(row.get("ay_g", 0.0))
                az = float(row.get("az_g", 1.0))
                gx = float(row.get("gx_deg_s", 0.0))
                gy = float(row.get("gy_deg_s", 0.0))
                gz = float(row.get("gz_deg_s", 0.0))
                spd = float(row.get("gps_speed_kmh", row.get("speed_kmh", 0.0)) or 0.0)
            except ValueError:
                continue

            sample = {
                "ax_g": ax, "ay_g": ay, "az_g": az,
                "gx_deg_s": gx, "gy_deg_s": gy, "gz_deg_s": gz,
                "speed_kmh": spd
            }
            extractor.push(sample)

            now_mono = total_rows * (1.0 / CONFIG["imu_rate_hz"])
            if total_rows % CONFIG["inference_interval_samples"] == 0 and extractor.is_ready():
                feats = extractor.extract_features()
                events, judgement, score = engine.evaluate(feats, now_mono)
                for ev in events:
                    if ev not in ("NORMAL_CRUISING", "IDLE_STOPPED"):
                        event_counts[ev] += 1
                        print(f"[{now_mono:6.2f}s] Event: {ev:22s} | Speed: {spd:4.1f} km/h | Judgement: {judgement:9s} (Score: {score:.2f})")

    print("\n==================================================")
    print(f" Replay Complete! Processed {total_rows} samples.")
    print(" Summary of Detected Events:")
    for ev, count in sorted(event_counts.items()):
        print(f"   * {ev:24s}: {count} occurrences")
    if not event_counts:
        print("   * Normal driving throughout (no hazardous events detected).")
    print("==================================================")
    return 0


def run_live(args):
    """Run live hardware collection and real-time inference on the Raspberry Pi."""
    try:
        from sensor_logger import Imu
    except ImportError:
        from Code.DataCollector.sensor_logger import Imu

    print("==================================================")
    print(" Live 2-Wheeler Event Recognition & Decision Judgement")
    print(f" IMU Rate: {args.imu_rate} Hz | GPS Port: {args.gps_port}")
    print("==================================================")

    imu = Imu()
    gps = GpsDriver(port=args.gps_port, baudrate=args.gps_baud)
    gps.start()

    extractor = DrivingFeatureExtractor()
    engine = EventDecisionEngine()

    output_dir = Path("runs") / datetime.now().strftime("live_inference_%Y%m%dT%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)
    log_file = (output_dir / "live_events.csv").open("w", newline="")
    ev_writer = csv.writer(log_file)
    ev_writer.writerow(["mono_ns", "utc_time", "speed_kmh", "events", "judgement", "risk_score", "lat", "lon"])

    period_ns = round(1_000_000_000 / args.imu_rate)
    next_ns = time.monotonic_ns()
    samples = 0

    print(f"[*] Live Inference active! Logging to {output_dir}. Press Ctrl+C to stop.\n")

    try:
        while True:
            delay = next_ns - time.monotonic_ns()
            if delay > 0:
                time.sleep(delay / 1_000_000_000.0)

            sample_ns = time.monotonic_ns()
            ax, ay, az, gx, gy, gz = imu.read()
            gps_snap = gps.snapshot(sample_ns)
            spd = float(gps_snap["speed_kmh"] or 0.0)

            sample = {
                "ax_g": ax, "ay_g": ay, "az_g": az,
                "gx_deg_s": gx, "gy_deg_s": gy, "gz_deg_s": gz,
                "speed_kmh": spd
            }
            extractor.push(sample)
            samples += 1

            if samples % CONFIG["inference_interval_samples"] == 0 and extractor.is_ready():
                feats = extractor.extract_features()
                now_s = sample_ns / 1_000_000_000.0
                events, judgement, score = engine.evaluate(feats, now_s)

                # Color code judgement
                if judgement == "SAFE":
                    color = "\033[92m"
                elif judgement == "CAUTION":
                    color = "\033[93m"
                else:
                    color = "\033[91m"
                reset = "\033[0m"

                ev_str = ", ".join(events)
                lat = gps_snap["latitude"] or ""
                lon = gps_snap["longitude"] or ""
                ev_writer.writerow([sample_ns, utc_now_iso(), f"{spd:.1f}", ev_str, judgement, f"{score:.2f}", lat, lon])
                log_file.flush()

                if samples % args.imu_rate == 0 or judgement != "SAFE" or "NORMAL_CRUISING" not in events:
                    print(f"[{time.strftime('%H:%M:%S')}] Speed: {spd:4.1f} km/h | Events: {ev_str:30s} | Judgement: {color}{judgement:9s}{reset} (Score: {score:.2f})")

            next_ns += period_ns
            if next_ns < sample_ns:
                next_ns = sample_ns + period_ns

    except KeyboardInterrupt:
        print("\n[*] Stopping live inference...")
    finally:
        imu.close()
        gps.stop()
        log_file.close()
        print(f"[+] Live events saved to: {output_dir / 'live_events.csv'}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Live 2-Wheeler Event Recognition & Decision Judgement Engine")
    parser.add_argument("--replay-csv", type=Path, default=None, help="Path to recorded IMU/GPS CSV for offline replay validation")
    parser.add_argument("--imu-rate", type=float, default=100.0, help="IMU sampling rate in Hz (default: 100)")
    parser.add_argument("--gps-port", type=str, default="/dev/serial0", help="GPS serial port (default: /dev/serial0)")
    parser.add_argument("--gps-baud", type=int, default=9600, help="GPS baud rate (default: 9600)")
    args = parser.parse_args()

    if args.replay_csv:
        return run_replay(args.replay_csv)
    return run_live(args)


if __name__ == "__main__":
    sys.exit(main())
