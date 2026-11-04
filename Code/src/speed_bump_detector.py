import json
from pathlib import Path

import numpy as np


class AdaptiveSpeedBumpDetector:
    """
    Speed bump detector with ADAPTIVE thresholds (replaces the fixed-threshold version
    below, which detected either far too many or far too few bumps depending on the road).

    Why the old one failed
    ----------------------
    Fixed limits (p2p pitch >= 9.5 deg/s, dy >= 3.5 px) mean: on a rough road / with camera
    shake *every* second crosses them (too many); with the threshold raised, real bumps on
    a smooth road are missed (too few). The noise level changes ride by ride and minute by minute.

    What this one does
    ------------------
    1. High-pass the video pitch rate (remove slow drift from hills / lean).
    2. Divide the pitch "kick" by the LOCAL noise level of the last/next ~20 s
       (robust MAD) -> a z-score. A bump must stand out from *its own* road, not from a
       global constant.
    3. Must be moving, not turning hard (body roll in turns looks like pitch).
    4. Non-maximum suppression: only the strongest peak within `refractory_sec` is kept
       (front + rear wheel of one bump = one event).
    5. The thresholds are tuned against the 184 hand-labelled speed breakers
       (Code/ML/p2_bump_tuning.py) and loaded from bump_detector_params.json if present.
    """
    PARAMS_FILE = Path(__file__).resolve().parents[1] / "ML" / "models" / "bump_detector_params.json"

    def __init__(self, z_thresh=4.0, refractory_sec=2.0, max_yaw_rate=12.0, local_window_sec=20.0,
                 peak_half_window_sec=0.35, min_road_mag=0.8, half_width_sec=0.5, load_tuned=True):
        self.z_thresh = z_thresh
        self.refractory_sec = refractory_sec
        self.max_yaw_rate = max_yaw_rate
        self.local_window_sec = local_window_sec
        self.peak_half_window_sec = peak_half_window_sec
        self.min_road_mag = min_road_mag
        self.half_width_sec = half_width_sec
        if load_tuned and self.PARAMS_FILE.exists():
            for k, v in json.load(open(self.PARAMS_FILE)).get("params", {}).items():
                setattr(self, k, v)

    @staticmethod
    def _rolling(x, k, fn):
        n = len(x)
        out = np.empty(n)
        h = k // 2
        for i in range(n):
            out[i] = fn(x[max(0, i - h): i + h + 1])
        return out

    def score(self, motion_records):
        """Per-record bump score (z-score of the local pitch kick). Exposed for tuning/plots."""
        t = np.array([r["timestamp"] for r in motion_records], float)
        pitch = np.array([r.get("pitch_rate_dps", 0.0) for r in motion_records], float)
        if len(t) < 10:
            return t, np.zeros(len(t))
        dt = float(np.median(np.diff(t)))
        # 1. high-pass: remove a 1.5 s running median
        hp = pitch - self._rolling(pitch, max(3, int(1.5 / dt)), np.median)
        # 2. peak-to-peak inside +-peak_half_window
        k = max(1, int(round(self.peak_half_window_sec / dt)))
        p2p = self._rolling(hp, 2 * k + 1, lambda w: w.max() - w.min())
        # 3. local noise level (robust), computed on a coarse grid for speed
        step = max(1, int(1.0 / dt))
        L = max(5, int(self.local_window_sec / dt))
        grid = np.arange(0, len(p2p), step)
        med = np.array([np.median(p2p[max(0, g - L // 2): g + L // 2 + 1]) for g in grid])
        mad = np.array([np.median(np.abs(p2p[max(0, g - L // 2): g + L // 2 + 1] - m)) for g, m in zip(grid, med)])
        med = np.interp(np.arange(len(p2p)), grid, med)
        mad = np.interp(np.arange(len(p2p)), grid, mad) * 1.4826 + 1e-3
        return t, (p2p - med) / mad

    def arrays(self, motion_records):
        """Everything the decision needs, computed once (lets the tuner try many thresholds fast)."""
        t, z = self.score(motion_records)
        yaw = np.array([abs(r.get("yaw_rate_dps", 0.0)) for r in motion_records])
        road = np.array([r.get("road_mag", 1.0) for r in motion_records])
        stat = np.array([bool(r.get("is_stationary", False)) for r in motion_records])
        dt = float(np.median(np.diff(t))) if len(t) > 1 else 0.1
        k = max(1, int(round(0.5 / dt)))
        yaw_win = self._rolling(yaw, 2 * k + 1, np.max) if len(t) else yaw
        return dict(t=t, z=z, yaw_win=yaw_win, road=road, stat=stat)

    def detect_speed_bumps(self, motion_records):
        if len(motion_records) < 10:
            return []
        return self.detect_from_arrays(**self.arrays(motion_records))

    def detect_from_arrays(self, t, z, yaw_win, road, stat):
        ok = (z >= self.z_thresh) & ~stat & (road >= self.min_road_mag) & (yaw_win <= self.max_yaw_rate)
        cand = np.flatnonzero(ok)
        # non-maximum suppression
        cand = cand[np.argsort(-z[cand])]
        taken = []
        for i in cand:
            if all(abs(t[i] - t[j]) > self.refractory_sec for j in taken):
                taken.append(i)
        events = []
        for i in sorted(taken):
            conf = float(min(0.97, 0.6 + 0.05 * (z[i] - self.z_thresh)))
            events.append({
                "label": "SPEED_BUMP",
                "start_time": round(max(0.0, t[i] - self.half_width_sec), 2),
                "end_time": round(t[i] + self.half_width_sec, 2),
                "duration": round(2 * self.half_width_sec, 2),
                "peak_time": round(float(t[i]), 2),
                "confidence": round(conf, 2),
                "visual_evidence": (f"Pitch kick {z[i]:.1f}x above the local road-noise level "
                                    f"while moving straight (adaptive threshold {self.z_thresh:.1f}).")
            })
        return events


class SpeedBumpDetector:
    """
    High-accuracy speed bump detector using strict biphasic pitch rate dynamics.

    Physical principle:
    Crossing a speed bump causes the vehicle's body to pitch UPWARD as the front axle
    mounts the bump (+ pitch rate) and then DOWNWARD as it crests and descends
    (- pitch rate). This creates an unambiguous sign change (positive <-> negative)
    with sharp peak-to-peak amplitude in the camera's vertical optical flow.

    Normal road vibrations, braking, and gradient changes produce single-sided
    pitch deviations with no sign change or low peak-to-peak amplitude.
    """

    def __init__(
        self,
        min_pos_pitch_rate=2.8,    # Minimum positive pitch rate (°/s) - climbing bump
        min_neg_pitch_rate=2.8,    # Minimum negative pitch rate (°/s) - descending bump
        min_p2p_pitch_rate=14.0,   # Minimum total peak-to-peak amplitude (°/s)
        min_dy_spike=4.5,          # Minimum vertical pixel displacement (px)
        max_yaw_rate=4.5,          # Suppress if vehicle is turning (avoids body-roll false positives)
        merge_gap_sec=2.0,         # Merge front- and rear-axle hits of the same bump
        max_bump_duration=2.5,     # Physical cap on crossing duration for one bump (seconds)
        min_bump_separation=2.8,   # Minimum time (s) between separate speed bumps on a road
    ):
        self.min_pos_pitch_rate = min_pos_pitch_rate
        self.min_neg_pitch_rate = min_neg_pitch_rate
        self.min_p2p_pitch_rate = min_p2p_pitch_rate
        self.min_dy_spike = min_dy_spike
        self.max_yaw_rate = max_yaw_rate
        self.merge_gap_sec = merge_gap_sec
        self.max_bump_duration = max_bump_duration
        self.min_bump_separation = min_bump_separation

    def detect_speed_bumps(self, motion_records):
        """
        Scans motion records with a temporal sliding window and returns
        a list of verified SPEED_BUMP event dicts.
        """
        n = len(motion_records)
        if n < 10:
            return []

        dt_avg = float(np.median([r["dt"] for r in motion_records[1:]])) if n > 1 else 0.1
        # Sliding window of ~0.4s on each side (total ~0.8s window)
        win_radius = max(3, int(round(0.40 / dt_avg)))

        candidates = []

        for i in range(win_radius, n - win_radius):
            rec = motion_records[i]
            t = rec["timestamp"]

            # Gate 1: Vehicle must be moving
            if rec.get("is_stationary", False):
                continue

            # Gate 2: Vehicle must not be turning (body roll mimics pitch)
            window = motion_records[i - win_radius : i + win_radius + 1]
            max_yaw = max(abs(w.get("yaw_rate_dps", 0.0)) for w in window)
            if max_yaw > self.max_yaw_rate:
                continue

            pitch_rates = [w.get("pitch_rate_dps", 0.0) for w in window]
            dy_values = [abs(w.get("dy_bg", 0.0)) for w in window]

            pos_peak = max(pitch_rates)
            neg_peak = min(pitch_rates)
            p2p = pos_peak - neg_peak
            max_dy = max(dy_values)

            # Gate 3: Strict biphasic check (both positive and negative phases must exist)
            has_positive = pos_peak >= self.min_pos_pitch_rate
            has_negative = neg_peak <= -self.min_neg_pitch_rate
            has_sign_change = any(
                pitch_rates[j] * pitch_rates[j + 1] < 0
                for j in range(len(pitch_rates) - 1)
            )

            if not (has_positive and has_negative and has_sign_change):
                continue

            # Gate 4: Amplitude and visual displacement check
            if p2p < self.min_p2p_pitch_rate or max_dy < self.min_dy_spike:
                continue

            candidates.append({
                "timestamp": t,
                "p2p": p2p,
                "pos_peak": pos_peak,
                "neg_peak": neg_peak,
                "max_dy": max_dy,
            })

        if not candidates:
            return []

        # Merge front-axle and rear-axle hits of the same bump
        raw_events = []
        cur_cluster = [candidates[0]]

        for cand in candidates[1:]:
            t_gap = cand["timestamp"] - cur_cluster[-1]["timestamp"]
            span = cand["timestamp"] - cur_cluster[0]["timestamp"]

            if t_gap <= self.merge_gap_sec and span <= self.max_bump_duration:
                cur_cluster.append(cand)
            else:
                ev = self._build_bump_event(cur_cluster)
                if ev:
                    raw_events.append(ev)
                cur_cluster = [cand]

        if cur_cluster:
            ev = self._build_bump_event(cur_cluster)
            if ev:
                raw_events.append(ev)

        # Enforce minimum separation between separate speed bumps
        # (A car does not hit two distinct speed bumps within ~2.8s)
        filtered_events = []
        for ev in raw_events:
            if not filtered_events:
                filtered_events.append(ev)
            else:
                prev_ev = filtered_events[-1]
                if (ev["start_time"] - prev_ev["end_time"]) < self.min_bump_separation:
                    # Keep the one with the higher shock amplitude
                    if ev["confidence"] > prev_ev["confidence"]:
                        filtered_events[-1] = ev
                else:
                    filtered_events.append(ev)

        return filtered_events

    def _build_bump_event(self, cluster):
        best = max(cluster, key=lambda c: c["p2p"])
        peak_t = best["timestamp"]
        p2p = best["p2p"]
        max_dy = best["max_dy"]

        start_t = round(max(0.0, cluster[0]["timestamp"] - 0.4), 2)
        end_t = round(cluster[-1]["timestamp"] + 0.4, 2)
        duration = round(min(end_t - start_t, self.max_bump_duration), 2)
        end_t = round(start_t + duration, 2)

        confidence = round(
            min(0.97, 0.78 + min(0.19, (p2p - self.min_p2p_pitch_rate) / 20.0 * 0.19)),
            2,
        )

        return {
            "label": "SPEED_BUMP",
            "start_time": start_t,
            "end_time": end_t,
            "duration": duration,
            "peak_time": peak_t,
            "confidence": confidence,
            "visual_evidence": (
                f"Confirmed biphasic pitch oscillation (pos {best['pos_peak']:+.1f}°/s -> "
                f"neg {best['neg_peak']:+.1f}°/s, P2P {p2p:.1f}°/s, dy {max_dy:.1f}px) "
                f"with sign change, consistent with axle crossing a speed bump."
            ),
        }
