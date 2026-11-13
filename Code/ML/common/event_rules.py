"""Configurable rule-based riding-event detection on synchronized IMU/GPS rows."""
from __future__ import annotations

import math
import statistics
from typing import Any


def _number(row: dict, *keys: str) -> float | None:
    for key in keys:
        try:
            value = float(row.get(key, ""))
            if math.isfinite(value):
                return value
        except (TypeError, ValueError):
            pass
    return None


def _median_smooth(values: list[float | None], radius: int = 2) -> list[float | None]:
    result = []
    for i in range(len(values)):
        chunk = [v for v in values[max(0, i-radius):i+radius+1] if v is not None]
        result.append(statistics.median(chunk) if chunk else None)
    return result


def _mask_events(times, mask, label, min_duration=0.0, padding=0.0, confidence=0.65):
    events = []
    start = None
    for i in range(len(mask) + 1):
        active = mask[i] if i < len(mask) else False
        if active and start is None:
            start = i
        elif not active and start is not None:
            end = i - 1
            duration = times[end] - times[start]
            if duration >= min_duration:
                events.append({
                    "label": label,
                    "start_s": round(max(times[0], times[start] - padding), 3),
                    "end_s": round(min(times[-1], times[end] + padding), 3),
                    "confidence": confidence,
                })
            start = None
    return events


def _merge(events, gap_s=0.25):
    merged = []
    for event in sorted(events, key=lambda e: (e["label"], e["start_s"], e["end_s"])):
        if (merged and merged[-1]["label"] == event["label"]
                and event["start_s"] <= merged[-1]["end_s"] + gap_s):
            merged[-1]["end_s"] = max(merged[-1]["end_s"], event["end_s"])
            merged[-1]["confidence"] = min(merged[-1]["confidence"], event["confidence"])
        else:
            merged.append(event.copy())
    return sorted(merged, key=lambda e: (e["start_s"], e["end_s"], e["label"]))


def detect(rows: list[dict[str, Any]], config: dict | None = None) -> list[dict]:
    """Return intervals using the project's configured rule thresholds.

    Input is the 104 Hz ``imu_camera_synced_v2.csv`` produced by sync_processor.py.
    Its acc_up_g channel is gravity-removed (approximately zero at rest), so bump
    detection thresholds its magnitude rather than subtracting 1 g again.
    """
    config = config or {}
    cfg = config.get("events", config)
    if len(rows) < 3:
        return []

    times = [_number(r, "elapsed_s") for r in rows]
    if any(t is None for t in times):
        raise ValueError("elapsed_s missing or invalid in synchronized sensor CSV")
    times = [float(t) for t in times]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("elapsed_s must be strictly increasing")

    def section(name, defaults):
        return {**defaults, **(cfg.get(name, {}) if isinstance(cfg.get(name, {}), dict) else {})}

    stop_cfg = section("stop", {"speed_below_kmh": 2.0, "min_duration_s": 1.0})
    start_cfg = section("start", {"from_below_kmh": 2.0, "to_above_kmh": 5.0, "transition_within_s": 3.0})
    straight_cfg = section("straight", {"speed_above_kmh": 5.0, "max_heading_change_deg": 20.0, "window_s": 3.0})
    turn_cfg = section("turn", {"min_heading_change_deg": 45.0, "max_heading_change_deg": 140.0, "max_duration_s": 15.0})
    uturn_cfg = section("uturn", {"min_heading_change_deg": 140.0, "max_duration_s": 25.0})
    bump_cfg = section("bump", {"vertical_accel_deviation_g": 0.35, "interval_padding_s": 0.5})

    speed = _median_smooth([
        _number(r, "gps_speed_kmh") if str(r.get("gps_valid", "1")).strip() not in ("0", "False", "false") else None
        for r in rows
    ])
    up = _median_smooth([_number(r, "acc_up_g") for r in rows])
    pitch = _median_smooth([_number(r, "gyro_pitch_dps") for r in rows])
    yaw = _median_smooth([_number(r, "gyro_yaw_dps") for r in rows])

    # Integrate yaw rate on the synchronized IMU timebase.
    cumulative = [0.0]
    for i in range(1, len(times)):
        dt = times[i] - times[i-1]
        y0 = yaw[i-1] or 0.0
        y1 = yaw[i] or 0.0
        cumulative.append(cumulative[-1] + (y0 + y1) * 0.5 * dt)

    events = []

    # Stop: low speed sustained, with low translational/rotational movement.
    quiet = []
    for i in range(len(rows)):
        motion_values = [v for v in (up[i], pitch[i], yaw[i]) if v is not None]
        low_motion = bool(motion_values) and abs(up[i] or 0.0) < 0.18 and abs(pitch[i] or 0.0) < 8.0 and abs(yaw[i] or 0.0) < 8.0
        quiet.append(speed[i] is not None and speed[i] < float(stop_cfg["speed_below_kmh"]) and low_motion)
    stop_events = _mask_events(times, quiet, "stop", float(stop_cfg["min_duration_s"]), confidence=0.78)
    events.extend(stop_events)

    # Start: speed crosses the configured threshold shortly after a low-speed period.
    start_events = []
    low = float(start_cfg["from_below_kmh"])
    high = float(start_cfg["to_above_kmh"])
    within = float(start_cfg["transition_within_s"])
    for i in range(1, len(times)):
        if speed[i] is None or speed[i] <= high:
            continue
        j = i - 1
        while j >= 0 and times[i] - times[j] <= within:
            if speed[j] is not None and speed[j] < low:
                start_events.append({"label": "start", "start_s": round(times[j], 3),
                                     "end_s": round(times[i], 3), "confidence": 0.65})
                break
            j -= 1
    events.extend(start_events)

    # Turning manoeuvres: use signed integrated heading change in a bounded window.
    # Positive yaw is left according to sync_processor.py.
    turn_masks = {"left_turn": [False] * len(rows), "right_turn": [False] * len(rows)}
    uturn_mask = [False] * len(rows)
    min_turn = float(turn_cfg["min_heading_change_deg"])
    max_turn = float(turn_cfg["max_heading_change_deg"])
    turn_window = float(turn_cfg["max_duration_s"])
    uturn_min = float(uturn_cfg["min_heading_change_deg"])
    uturn_window = float(uturn_cfg["max_duration_s"])
    for i, now in enumerate(times):
        j = i
        while j > 0 and now - times[j-1] <= max(turn_window, uturn_window):
            j -= 1
        angle = cumulative[i] - cumulative[j]
        moving = speed[i] is not None and speed[i] > 3.0
        if moving and min_turn <= angle <= max_turn:
            turn_masks["left_turn"][i] = True
        elif moving and -max_turn <= angle <= -min_turn:
            turn_masks["right_turn"][i] = True
        if abs(angle) >= uturn_min:
            # A U-turn may include a brief stop; require some movement in its window.
            recent = [speed[k] for k in range(j, i+1) if speed[k] is not None]
            if recent and max(recent) > 3.0:
                uturn_mask[i] = True

    events.extend(_mask_events(times, turn_masks["left_turn"], "left_turn", 0.5, confidence=0.62))
    events.extend(_mask_events(times, turn_masks["right_turn"], "right_turn", 0.5, confidence=0.62))
    events.extend(_mask_events(times, uturn_mask, "u_turn", 0.5, confidence=0.65))

    # Speed breaker: sync_processor exports gravity-removed acc_up_g (zero at rest).
    bump_threshold = float(bump_cfg["vertical_accel_deviation_g"])
    bump_peaks = []
    for i in range(len(rows)):
        if up[i] is not None and pitch[i] is not None and abs(up[i]) > bump_threshold and (speed[i] or 0) > 3.0:
            if abs(pitch[i]) >= 4.0:
                bump_peaks.append(i)
    half_pad = float(bump_cfg["interval_padding_s"])
    for i in bump_peaks:
        events.append({"label": "speed_breaker", "start_s": round(max(times[0], times[i]-half_pad), 3),
                       "end_s": round(min(times[-1], times[i]+half_pad), 3), "confidence": 0.55})

    # Straight: moving, and heading changes by less than the configured amount
    # across the configured 3-second window. This intentionally may coexist with bumps.
    window = float(straight_cfg["window_s"])
    straight_mask = [False] * len(rows)
    for i, now in enumerate(times):
        j = i
        while j > 0 and now - times[j-1] < window:
            j -= 1
        if now - times[j] >= window * 0.8:
            change = abs(cumulative[i] - cumulative[j])
            straight_mask[i] = (speed[i] is not None
                                and speed[i] > float(straight_cfg["speed_above_kmh"])
                                and change < float(straight_cfg["max_heading_change_deg"]))
    # Remove portions covered by turns, U-turns or stops, but allow bump overlap.
    excluded = []
    for i, now in enumerate(times):
        excluded.append(any(e["label"] in ("left_turn", "right_turn", "u_turn", "stop")
                            and e["start_s"] <= now <= e["end_s"] for e in events))
    straight_mask = [active and not excluded[i] for i, active in enumerate(straight_mask)]
    events.extend(_mask_events(times, straight_mask, "straight", 1.0, confidence=0.60))

    return _merge(events)
