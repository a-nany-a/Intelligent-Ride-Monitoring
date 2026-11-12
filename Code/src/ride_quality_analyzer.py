"""
ride_quality_analyzer.py
------------------------
Computes per-second riding quality scores by combining:
  - Vehicle body dynamics (yaw rate, pitch rate) from optical flow kinematics
  - Road surface depth texture from monocular depth estimation
  - Forward obstacle proximity

Riding Quality Score (0 – 100)
-------------------------------
100 = perfectly smooth, flat road, no sudden movements.
 70+ = good road, minor vibrations acceptable.
 50  = noticeable discomfort, frequent bumps or abrupt steering.
  0  = very rough road or dangerous proximity events.

The score is composed of four independent sub-scores, each normalised [0, 1]:

  1. Smoothness Score:
       Measures how gentle yaw and pitch angular velocities are.
       High pitch rate variance = vehicle body rocking → low score.
       High yaw rate variance = erratic steering → low score.

  2. Road Texture Score:
       Measures depth uniformity in the road region.
       Low standard deviation in road depth = flat, smooth road.
       High std = uneven or rough surface ahead.

  3. Proximity Safety Score:
       Measures forward clearance from depth map.
       High clearance = no close obstacles = higher score.

  4. Bump Penalty:
       Every confirmed SPEED_BUMP event within the window reduces the score.
"""

import numpy as np


class RideQualityAnalyzer:

    def __init__(
        self,
        window_sec=5.0,          # Analysis window (seconds)
        step_sec=1.0,            # Score output interval (seconds)
        # Weight of each sub-score
        weight_smoothness=0.40,
        weight_texture=0.30,
        weight_proximity=0.20,
        weight_bump_penalty=0.10,
        # Normalisation constants (tuned to typical driving)
        max_pitch_rate_std=12.0,     # °/s — anything above this is very rough
        max_yaw_rate_std=10.0,       # °/s — anything above this is very erratic
        max_road_depth_std=0.25,     # depth units — above this = very uneven road
        min_safe_clearance=0.30,     # depth units — below this = dangerously close
    ):
        self.window_sec = window_sec
        self.step_sec = step_sec
        self.w_smooth = weight_smoothness
        self.w_texture = weight_texture
        self.w_proximity = weight_proximity
        self.w_bump = weight_bump_penalty
        self.max_pitch_std = max_pitch_rate_std
        self.max_yaw_std = max_yaw_rate_std
        self.max_depth_std = max_road_depth_std
        self.min_clearance = min_safe_clearance

    # ------------------------------------------------------------------
    def compute_scores(self, motion_records, depth_records, bump_events):
        """
        Compute per-second riding quality scores.

        Parameters
        ----------
        motion_records : list[dict]
            Output from VisualMotionAnalyzer.compute_step() — contains
            timestamp, pitch_rate_dps, yaw_rate_dps, etc.
        depth_records  : list[dict]
            Output from DepthAnalyzer.compute_depth() metrics per frame —
            timestamp, road_depth_mean, road_depth_std, forward_clearance.
        bump_events    : list[dict]
            Detected SPEED_BUMP events from SpeedBumpDetector.

        Returns
        -------
        list[dict] — one entry per step_sec interval.
        """
        if not motion_records:
            return []

        t_start = motion_records[0]["timestamp"]
        t_end   = motion_records[-1]["timestamp"]

        scores = []
        t = t_start + self.window_sec / 2  # centre of first window

        while t <= t_end:
            w_start = t - self.window_sec / 2
            w_end   = t + self.window_sec / 2

            # Slice motion records in this window
            m_window = [r for r in motion_records
                        if w_start <= r["timestamp"] <= w_end]

            # Slice depth records in this window
            d_window = [r for r in depth_records
                        if w_start <= r["timestamp"] <= w_end]

            # Count speed bumps in window
            bumps_in_window = sum(
                1 for b in bump_events
                if w_start <= b.get("peak_time", b["start_time"]) <= w_end
            )

            # --- Sub-score 1: Smoothness ---
            smoothness = self._smoothness_score(m_window)

            # --- Sub-score 2: Road texture (depth) ---
            texture = self._texture_score(d_window)

            # --- Sub-score 3: Forward proximity ---
            proximity = self._proximity_score(d_window)

            # --- Sub-score 4: Bump penalty ---
            bump_score = max(0.0, 1.0 - bumps_in_window * 0.5)

            # --- Composite score [0–100] ---
            composite = (
                self.w_smooth    * smoothness +
                self.w_texture   * texture    +
                self.w_proximity * proximity  +
                self.w_bump      * bump_score
            ) * 100.0

            # Ride quality label
            label = self._quality_label(composite)

            scores.append({
                "timestamp":           round(t, 2),
                "window_start":        round(w_start, 2),
                "window_end":          round(w_end, 2),
                "riding_quality_score": round(composite, 1),
                "quality_label":        label,
                "smoothness_score":    round(smoothness * 100, 1),
                "road_texture_score":  round(texture    * 100, 1),
                "proximity_score":     round(proximity  * 100, 1),
                "speed_bumps_in_window": bumps_in_window,
                # Raw diagnostics for debugging / export
                "pitch_rate_std":      self._pitch_std(m_window),
                "yaw_rate_std":        self._yaw_std(m_window),
                "avg_road_depth_std":  self._avg_depth_std(d_window),
                "min_forward_clearance": self._min_clearance(d_window),
            })

            t += self.step_sec

        return scores

    # ------------------------------------------------------------------
    # Sub-score helpers
    # ------------------------------------------------------------------

    def _pitch_std(self, records):
        vals = [r.get("pitch_rate_dps", 0.0) for r in records]
        return round(float(np.std(vals)), 3) if vals else 0.0

    def _yaw_std(self, records):
        vals = [r.get("yaw_rate_dps", 0.0) for r in records]
        return round(float(np.std(vals)), 3) if vals else 0.0

    def _avg_depth_std(self, records):
        vals = [r.get("road_depth_std", 0.0) for r in records]
        return round(float(np.mean(vals)), 4) if vals else 0.0

    def _min_clearance(self, records):
        vals = [r.get("forward_clearance", 1.0) for r in records]
        return round(float(np.min(vals)), 4) if vals else 1.0

    def _smoothness_score(self, records):
        """Higher = smoother body dynamics."""
        if not records:
            return 1.0
        pitch_std = self._pitch_std(records)
        yaw_std   = self._yaw_std(records)
        # Clamp and invert: 0 = max roughness, 1 = perfectly smooth
        p_norm = min(pitch_std / self.max_pitch_std, 1.0)
        y_norm = min(yaw_std   / self.max_yaw_std,   1.0)
        return float(1.0 - 0.6 * p_norm - 0.4 * y_norm)

    def _texture_score(self, records):
        """Higher = more uniform road depth = smoother road surface."""
        if not records:
            return 0.75  # neutral default
        avg_std = self._avg_depth_std(records)
        norm = min(avg_std / self.max_depth_std, 1.0)
        return float(1.0 - norm)

    def _proximity_score(self, records):
        """Higher = no close obstacles ahead."""
        if not records:
            return 1.0
        min_cl = self._min_clearance(records)
        # If clearance < min_safe_clearance → score drops sharply
        if min_cl >= self.min_clearance:
            return 1.0
        return float(min_cl / self.min_clearance)

    @staticmethod
    def _quality_label(score):
        if score >= 85:
            return "EXCELLENT"
        elif score >= 70:
            return "GOOD"
        elif score >= 50:
            return "MODERATE"
        elif score >= 30:
            return "POOR"
        else:
            return "VERY_POOR"
