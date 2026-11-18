import numpy as np


class SpeedBumpDetector:
    """
    High-accuracy speed bump detector using strict biphasic pitch rate dynamics
    and shock impulse (pitch acceleration / jerk) gating.

    Physical principle:
    Crossing a speed bump causes the vehicle's body to pitch UPWARD as the front tire
    mounts the bump (+ pitch rate, positive jerk) and then DOWNWARD as it crests and
    descends (- pitch rate, negative jerk). This creates an unambiguous sign change
    (positive <-> negative) with sharp peak-to-peak amplitude and a high pitch
    acceleration spike (> 35 °/s^2) in the camera's optical flow.

    Normal road vibrations, braking, and road gradient changes produce single-sided
    pitch deviations with no sign change, low peak-to-peak amplitude, and low jerk.
    """

    def __init__(
        self,
        min_pos_pitch_rate=1.8,    # Minimum positive pitch rate (°/s) - mounting bump
        min_neg_pitch_rate=1.8,    # Minimum negative pitch rate (°/s) - descending bump
        min_p2p_pitch_rate=6.5,    # Minimum total peak-to-peak amplitude (°/s)
        min_pitch_accel=35.0,      # Minimum pitch acceleration/jerk spike (°/s^2)
        min_dy_spike=1.5,          # Minimum vertical pixel displacement in downscaled flow (px)
        max_yaw_rate=18.0,         # Suppress if vehicle is in hard turn; allows normal handlebar wobble
        min_road_mag=0.35,         # Minimum road motion magnitude (ensures vehicle is moving forward)
        merge_gap_sec=1.6,         # Merge front- and rear-tire hits of the same bump (seconds)
        max_bump_duration=2.5,     # Physical cap on crossing duration for one bump (seconds)
        min_bump_separation=1.8,   # Minimum time (s) between separate speed bumps on a road
        **kwargs,                  # Absorb any extra params
    ):
        self.min_pos_pitch_rate = min_pos_pitch_rate
        self.min_neg_pitch_rate = min_neg_pitch_rate
        self.min_p2p_pitch_rate = min_p2p_pitch_rate
        self.min_pitch_accel = min_pitch_accel
        self.min_dy_spike = min_dy_spike
        self.max_yaw_rate = max_yaw_rate
        self.min_road_mag = min_road_mag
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

            window = motion_records[i - win_radius : i + win_radius + 1]

            # Gate 2: Vehicle must not be turning hard (body roll mimics pitch)
            max_yaw = max(abs(w.get("yaw_rate_dps", 0.0)) for w in window)
            if max_yaw > self.max_yaw_rate:
                continue

            # Gate 3: Vehicle must have forward road translation
            max_road = max(w.get("road_mag", 0.0) for w in window)
            if max_road < self.min_road_mag:
                continue

            pitch_rates = [w.get("pitch_rate_dps", 0.0) for w in window]
            pitch_accels = [abs(w.get("pitch_accel_dps2", 0.0)) for w in window]
            dy_values = [abs(w.get("dy_bg", 0.0)) for w in window]

            pos_peak = max(pitch_rates)
            neg_peak = min(pitch_rates)
            p2p = pos_peak - neg_peak
            max_accel = max(pitch_accels) if pitch_accels else 0.0
            max_dy = max(dy_values) if dy_values else 0.0

            # Gate 4: Strict biphasic check (both positive and negative phases must exist)
            has_positive = pos_peak >= self.min_pos_pitch_rate
            has_negative = neg_peak <= -self.min_neg_pitch_rate
            has_sign_change = any(
                pitch_rates[j] * pitch_rates[j + 1] < 0
                for j in range(len(pitch_rates) - 1)
            )

            if not (has_positive and has_negative and has_sign_change):
                continue

            # Gate 5: Shock impulse / jerk check:
            # Genuine speed bumps produce a sharp pitch jerk / acceleration spike (>= 35 °/s^2)
            # or very strong peak-to-peak rotation (>= 14 °/s)
            has_shock = (p2p >= self.min_p2p_pitch_rate and max_accel >= self.min_pitch_accel) or (p2p >= 14.0)
            if not has_shock or max_dy < self.min_dy_spike:
                continue

            candidates.append({
                "timestamp": t,
                "p2p": p2p,
                "pos_peak": pos_peak,
                "neg_peak": neg_peak,
                "max_accel": max_accel,
                "max_dy": max_dy,
            })

        if not candidates:
            return []

        # Merge front-tire and rear-tire hits of the same bump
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

        # Enforce minimum separation between distinct speed bumps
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
        max_accel = best["max_accel"]
        max_dy = best["max_dy"]

        start_t = round(max(0.0, cluster[0]["timestamp"] - 0.4), 2)
        end_t = round(cluster[-1]["timestamp"] + 0.4, 2)
        duration = round(min(end_t - start_t, self.max_bump_duration), 2)
        end_t = round(start_t + duration, 2)

        confidence = round(
            min(0.98, 0.82 + min(0.16, (max_accel - self.min_pitch_accel) / 250.0 * 0.16)),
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
                f"Confirmed biphasic pitch shock (pos {best['pos_peak']:+.1f}°/s -> "
                f"neg {best['neg_peak']:+.1f}°/s, P2P {p2p:.1f}°/s, jerk/accel {max_accel:.1f}°/s², dy {max_dy:.1f}px) "
                f"consistent with scooter axle crossing a speed bump."
            ),
        }


class AdaptiveSpeedBumpDetector(SpeedBumpDetector):
    """
    Backward-compatible alias for SpeedBumpDetector.
    Accepts tuned parameters directly or via kwargs.
    """

    def __init__(self, *args, load_tuned=False, **kwargs):
        super().__init__(*args, **kwargs)