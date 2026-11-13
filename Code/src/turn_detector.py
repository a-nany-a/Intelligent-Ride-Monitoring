class TurnDetector:
    """
    Robust turn and U-turn detector using angular velocity integration,
    maneuver duration analysis, and heading reversal criteria.

    Physical & visual principles:
    -----------------------------
    1. U-TURN vs STANDARD TURN:
       - A U-turn reverses the vehicle's heading (180° physically). In the forward
         camera's integrated optical flow, this corresponds to an accumulated rotation
         of >= 75° (typically 80° - 140°). U-turns are sustained maneuvers that take
         between 3.5s and 25.0s.
       - A standard street turn (LEFT or RIGHT) turns through a street corner (~90°
         physically), yielding 25° to 70° in integrated optical flow over a short duration
         (typically 1.5s - 7.5s).
       - Any maneuver accumulating >= 75° is a U-turn and MUST NEVER be classified
         as a standard "LEFT" or "RIGHT".

    2. TURNS vs ROAD CURVES (STRAIGHT):
       - Gentle highway/road curves produce low, gradual yaw rates (3-8°/s) with low
         average rate (< 4.5°/s) and last for 10-30+ seconds.
       - Genuine intersection turns have an active steering peak (>= 10.0°/s) and
         complete within ~8 seconds.
    """

    def __init__(
        self,
        min_yaw_rate=3.0,             # Threshold to detect active steering onset (°/s)
        min_peak_yaw_rate=10.0,       # Minimum peak yaw rate for standard LEFT/RIGHT turn (°/s)
        min_avg_yaw_rate=4.5,         # Minimum average yaw rate (°/s) to reject gradual road curves
        min_turn_deg=25.0,            # Minimum degrees accumulated for standard LEFT/RIGHT turn
        max_turn_deg=75.0,            # Upper bound for standard turn (above this is U-turn)
        max_turn_duration=8.0,        # Maximum realistic duration for standard intersection turn (s)
        uturn_threshold_deg=75.0,     # Heading change threshold indicating U-turn reversal (°)
        min_uturn_duration=3.5,       # Minimum duration for U-turn (s)
        max_uturn_duration=25.0,      # Maximum duration for U-turn (s)
        counter_steer_tolerance=1.5,  # Seconds of opposite steering to absorb during a maneuver
        stationary_pause_tolerance=2.5,  # Seconds of stationary pause to absorb (waiting in turn)
        **kwargs,                      # Absorb extra params from video_detector_params.json
    ):
        self.min_yaw_rate = min_yaw_rate
        self.min_peak_yaw_rate = min_peak_yaw_rate
        self.min_avg_yaw_rate = min_avg_yaw_rate
        self.min_turn_deg = min_turn_deg
        self.max_turn_deg = max_turn_deg
        self.max_turn_duration = max_turn_duration
        self.uturn_threshold_deg = uturn_threshold_deg
        self.min_uturn_duration = min_uturn_duration
        self.max_uturn_duration = max_uturn_duration
        self.counter_steer_tolerance = counter_steer_tolerance
        self.stationary_pause_tolerance = stationary_pause_tolerance

    def detect_turns(self, motion_records):
        """
        Scans motion records, groups continuous turning segments,
        and classifies into LEFT, RIGHT, or U_TURN.
        """
        events = []
        n = len(motion_records)
        if n == 0:
            return events

        i = 0
        while i < n:
            rec = motion_records[i]
            yaw_rate = rec.get("yaw_rate_dps", 0.0)

            # Check if active steering begins
            if abs(yaw_rate) >= self.min_yaw_rate and not rec.get("is_stationary", False):
                turn_sign = 1 if yaw_rate > 0 else -1
                start_t = rec["timestamp"]
                accum_deg = 0.0
                peak_rate = abs(yaw_rate)
                j = i
                last_active_j = i
                pause_time = 0.0
                counter_time = 0.0

                while j < n:
                    r = motion_records[j]

                    # Stationary pause mid-turn (e.g. waiting for oncoming traffic)
                    if r.get("is_stationary", False):
                        pause_time += r.get("dt", 0.1)
                        if pause_time > self.stationary_pause_tolerance:
                            break
                        j += 1
                        continue

                    curr_rate = r.get("yaw_rate_dps", 0.0)
                    curr_sign = 1 if curr_rate > 0 else -1

                    if curr_sign == turn_sign and abs(curr_rate) >= self.min_yaw_rate:
                        accum_deg += r.get("yaw_delta_deg", 0.0)
                        peak_rate = max(peak_rate, abs(curr_rate))
                        last_active_j = j
                        pause_time = 0.0
                        counter_time = 0.0
                    elif curr_sign == turn_sign:
                        # Low rate in the same direction
                        accum_deg += r.get("yaw_delta_deg", 0.0)
                        gap = r["timestamp"] - motion_records[last_active_j]["timestamp"]
                        if gap > 1.5:
                            break
                    else:
                        # Opposite steering: allow brief counter-steer/wheel centering
                        counter_time += r.get("dt", 0.1)
                        if counter_time > self.counter_steer_tolerance:
                            break

                    j += 1

                end_t = motion_records[last_active_j]["timestamp"]
                duration = round(end_t - start_t, 2)
                abs_accum = abs(accum_deg)

                if duration >= 0.8:
                    avg_rate = abs_accum / duration if duration > 0 else 0.0

                    # -------------------------------------------------------------
                    # CATEGORY 1: U-TURN
                    # Large accumulated rotation (>= 75°) indicating heading reversal.
                    # Must NEVER be classified as a simple LEFT or RIGHT.
                    # -------------------------------------------------------------
                    if abs_accum >= self.uturn_threshold_deg:
                        if duration >= self.min_uturn_duration and duration <= self.max_uturn_duration:
                            confidence = min(
                                0.98,
                                0.82 + min(0.16, (abs_accum - self.uturn_threshold_deg) / 40.0 * 0.16),
                            )
                            direction_str = "left" if accum_deg > 0 else "right"
                            events.append({
                                "label": "U_TURN",
                                "start_time": round(start_t, 2),
                                "end_time": round(end_t, 2),
                                "duration": duration,
                                "accumulated_degrees": round(accum_deg, 1),
                                "confidence": round(confidence, 2),
                                "visual_evidence": (
                                    f"Sustained visual scene rotation of {accum_deg:+.1f}° ({direction_str}-handed) "
                                    f"over {duration:.1f}s with peak yaw rate {peak_rate:.1f}°/s indicating complete heading reversal."
                                ),
                            })

                    # -------------------------------------------------------------
                    # CATEGORY 2: STANDARD INTERSECTION TURN (LEFT / RIGHT)
                    # Must be a discrete corner turn:
                    # - Accumulated degrees between 25° and 75°
                    # - Duration <= 8.0s (not a prolonged winding road)
                    # - Peak yaw rate >= 10.0°/s (not a gentle drift)
                    # - Average yaw rate >= 4.5°/s (not a slow curve)
                    # -------------------------------------------------------------
                    elif self.min_turn_deg <= abs_accum < self.max_turn_deg:
                        is_genuine_turn = (
                            duration <= self.max_turn_duration
                            and peak_rate >= self.min_peak_yaw_rate
                            and avg_rate >= self.min_avg_yaw_rate
                        )
                        if is_genuine_turn:
                            label = "LEFT" if accum_deg > 0 else "RIGHT"
                            confidence = min(0.95, 0.72 + min(0.23, abs_accum / 75.0 * 0.23))
                            events.append({
                                "label": label,
                                "start_time": round(start_t, 2),
                                "end_time": round(end_t, 2),
                                "duration": duration,
                                "accumulated_degrees": round(accum_deg, 1),
                                "confidence": round(confidence, 2),
                                "visual_evidence": (
                                    f"Road trajectory and camera viewpoint rotated {accum_deg:+.1f}° to the "
                                    f"{label.lower()} over {duration:.1f}s (peak yaw rate {peak_rate:.1f}°/s)."
                                ),
                            })

                i = max(j, i + 1)
            else:
                i += 1

        return events