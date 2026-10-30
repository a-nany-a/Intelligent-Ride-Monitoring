import numpy as np


class SpeedBumpDetector:
    """
    High-accuracy speed bump detector using biphasic vertical pitch dynamics.
    
    Physical principle:
    Crossing a speed bump causes the vehicle's front and rear axles to pitch
    upward then downward, producing a distinct biphasic pitch rate transient
    (positive to negative zero-crossing or high peak-to-peak amplitude)
    while traveling forward at driving speeds.
    """
    def __init__(
        self,
        min_p2p_pitch_rate=9.5,     # Minimum peak-to-peak pitch rate in deg/s
        min_dy_spike=3.5,           # Minimum vertical pixel displacement
        max_yaw_rate=4.5,           # Suppress if vehicle is turning (avoids body roll false positives)
        merge_gap_sec=1.6,          # Merge front & rear axle hits
        max_bump_duration=2.5       # Strict physical cap on individual speed bump duration
    ):
        self.min_p2p_pitch_rate = min_p2p_pitch_rate
        self.min_dy_spike = min_dy_spike
        self.max_yaw_rate = max_yaw_rate
        self.merge_gap_sec = merge_gap_sec
        self.max_bump_duration = max_bump_duration

    def detect_speed_bumps(self, motion_records):
        """
        Analyzes motion records with temporal sliding window to detect discrete
        speed bump crossing events.
        """
        n = len(motion_records)
        if n < 10:
            return []

        # Find timestamp interval step (e.g. 0.1s at 10 fps)
        dt_avg = np.median([r["dt"] for r in motion_records[1:]]) if n > 1 else 0.1
        # Sliding window of ~0.7 seconds (±3-4 samples)
        win_radius = max(3, int(round(0.35 / dt_avg)))

        candidates = []

        for i in range(win_radius, n - win_radius):
            rec = motion_records[i]
            t = rec["timestamp"]

            # 1. Vehicle must not be stationary
            if rec.get("is_stationary", False):
                continue

            # 2. Window slice around current timestamp
            window = motion_records[i - win_radius : i + win_radius + 1]

            # 3. Suppress if car is turning (yaw rate exceeds threshold)
            max_yaw = max(abs(w.get("yaw_rate_dps", 0.0)) for w in window)
            if max_yaw > self.max_yaw_rate:
                continue

            # 4. Check pitch rate dynamics
            pitch_rates = [w.get("pitch_rate_dps", 0.0) for w in window]
            dy_values = [abs(w.get("dy_bg", 0.0)) for w in window]

            pos_peak = max(pitch_rates)
            neg_peak = min(pitch_rates)
            p2p = pos_peak - neg_peak
            max_dy = max(dy_values)

            # Valid candidate if pitch transient exceeds thresholds
            if p2p >= self.min_p2p_pitch_rate and max_dy >= self.min_dy_spike:
                candidates.append({
                    "timestamp": t,
                    "p2p": p2p,
                    "pos_peak": pos_peak,
                    "neg_peak": neg_peak,
                    "max_dy": max_dy
                })

        if not candidates:
            return []

        # Merge close candidate points (front & rear axle crossings of same bump)
        events = []
        cur_cluster = [candidates[0]]

        for cand in candidates[1:]:
            t_gap = cand["timestamp"] - cur_cluster[-1]["timestamp"]
            span = cand["timestamp"] - cur_cluster[0]["timestamp"]

            if t_gap <= self.merge_gap_sec and span <= self.max_bump_duration:
                cur_cluster.append(cand)
            else:
                event = self._build_bump_event(cur_cluster)
                if event:
                    events.append(event)
                cur_cluster = [cand]

        if cur_cluster:
            event = self._build_bump_event(cur_cluster)
            if event:
                events.append(event)

        return events

    def _build_bump_event(self, cluster):
        # Center the event around the peak shock
        best_cand = max(cluster, key=lambda c: c["p2p"])
        peak_t = best_cand["timestamp"]
        p2p = best_cand["p2p"]
        max_dy = best_cand["max_dy"]

        start_t = round(max(0.0, cluster[0]["timestamp"] - 0.4), 2)
        end_t = round(cluster[-1]["timestamp"] + 0.4, 2)
        duration = round(end_t - start_t, 2)

        # Cap duration strictly to physical vehicle crossing time
        if duration > self.max_bump_duration:
            duration = self.max_bump_duration
            end_t = round(start_t + duration, 2)

        confidence = min(0.97, 0.75 + min(0.20, (p2p - self.min_p2p_pitch_rate) / 15.0 * 0.20))

        return {
            "label": "SPEED_BUMP",
            "start_time": start_t,
            "end_time": end_t,
            "duration": duration,
            "peak_time": peak_t,
            "confidence": round(confidence, 2),
            "visual_evidence": (
                f"Biphasic vertical pitch oscillation (peak-to-peak rate {p2p:.1f}°/s, "
                f"vertical shift {max_dy:.1f}px) across road surface indicative of axle crossing speed bump."
            )
        }
