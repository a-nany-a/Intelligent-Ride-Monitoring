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
        min_yaw_rate=4.0,             # Threshold to detect active steering onset (°/s)
        min_peak_yaw_rate=15.0,       # Minimum peak yaw rate for standard LEFT/RIGHT turn (°/s)
        min_avg_yaw_rate=6.0,         # Minimum average yaw rate (°/s) to reject gradual road curves
        min_turn_deg=30.0,            # Minimum degrees accumulated for standard corner turn (slight deviations stay STRAIGHT)
        max_turn_deg=60.0,            # Upper bound for standard turn (above this is U-turn)
        max_turn_duration=7.5,        # Maximum realistic duration for standard intersection turn (s)
        uturn_threshold_deg=60.0,     # Heading change threshold indicating U-turn reversal (°)
        uturn_fast_deg=45.0,          # Lower degree threshold for fast tight U-turns (high peak yaw rate)
        uturn_fast_peak=30.0,         # Peak yaw rate required for fast-turn U-turn fallback (°/s)
        uturn_fast_min_dur=3.0,       # Min duration for fast-turn U-turn fallback (s)
        min_uturn_duration=3.0,       # Minimum duration for U-turn (s)
        max_uturn_duration=25.0,      # Maximum duration for U-turn (s)
        counter_steer_tolerance=3.0,  # Seconds of opposite steering to absorb during a maneuver (avoids splitting U-turns)
        same_dir_gap_tolerance=2.5,   # Seconds of low-rate same-direction gap to absorb (easing out of turn)
        stationary_pause_tolerance=3.0,  # Seconds of stationary pause to absorb (waiting in turn)
        **kwargs,                      # Absorb extra params from video_detector_params.json
    ):
        self.min_yaw_rate = min_yaw_rate
        self.min_peak_yaw_rate = min_peak_yaw_rate
        self.min_avg_yaw_rate = min_avg_yaw_rate
        self.min_turn_deg = min_turn_deg
        self.max_turn_deg = max_turn_deg
        self.max_turn_duration = max_turn_duration
        self.uturn_threshold_deg = uturn_threshold_deg
        self.uturn_fast_deg = uturn_fast_deg
        self.uturn_fast_peak = uturn_fast_peak
        self.uturn_fast_min_dur = uturn_fast_min_dur
        self.min_uturn_duration = min_uturn_duration
        self.max_uturn_duration = max_uturn_duration
        self.counter_steer_tolerance = counter_steer_tolerance
        self.same_dir_gap_tolerance = same_dir_gap_tolerance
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

            # Check if active steering begins.
            # Skip records with very high road flow (speed bump shock or large optical-flow spike)
            # so that bump noise cannot initiate a turn window and consume the upcoming U-turn.
            road_mag = rec.get("road_mag", 0.0)
            if abs(yaw_rate) >= self.min_yaw_rate and not rec.get("is_stationary", False) and road_mag < 6.0:
                turn_sign = 1 if yaw_rate > 0 else -1
                start_t = rec["timestamp"]
                accum_deg = 0.0
                peak_rate = abs(yaw_rate)
                j = i
                last_active_j = i
                pause_time = 0.0
                counter_time = 0.0
                first_counter_j = None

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
                        first_counter_j = None
                    elif curr_sign == turn_sign:
                        # Low rate in the same direction: still turning or easing out
                        accum_deg += r.get("yaw_delta_deg", 0.0)
                        last_active_j = j
                        gap = r["timestamp"] - motion_records[last_active_j]["timestamp"]
                        if gap > self.same_dir_gap_tolerance:
                            break
                    else:
                        # Opposite steering: allow brief counter-steer/wheel centering
                        if first_counter_j is None:
                            first_counter_j = j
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
                    # Heading reversal criteria (ANY of the following):
                    #   a) Accumulated rotation >= uturn_threshold_deg (60°)
                    #   b) Fast tight scooter U-turn: >= uturn_fast_deg (45°),
                    #      peak yaw rate >= uturn_fast_peak (30°/s),
                    #      and duration >= uturn_fast_min_dur (3.0s)
                    #   c) Legacy fallback: >= 55° with duration >= 4.0s, peak >= 22°/s
                    # Must NEVER be classified as a simple LEFT or RIGHT.
                    # -------------------------------------------------------------
                    is_uturn = (
                        abs_accum >= self.uturn_threshold_deg
                        or (abs_accum >= self.uturn_fast_deg and peak_rate >= self.uturn_fast_peak and duration >= self.uturn_fast_min_dur)
                        or (abs_accum >= 55.0 and duration >= 4.0 and peak_rate >= 22.0)
                    )
                    if is_uturn:
                        if duration >= self.min_uturn_duration and duration <= self.max_uturn_duration:
                            confidence = min(
                                0.98,
                                0.84 + min(0.14, max(0.0, abs_accum - 45.0) / 55.0 * 0.14),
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
                    # - Accumulated degrees between min_turn_deg (30°) and uturn_threshold_deg (60°)
                    # - Duration <= 7.5s (not a prolonged winding road)
                    # - Peak yaw rate >= 15.0°/s (not a gentle drift)
                    # - Average yaw rate >= 6.0°/s (not a slow curve)
                    # Slight deviations (< 30°) are rejected and remain STRAIGHT.
                    # -------------------------------------------------------------
                    elif self.min_turn_deg <= abs_accum < self.uturn_threshold_deg:
                        is_genuine_turn = (
                            duration <= self.max_turn_duration
                            and peak_rate >= self.min_peak_yaw_rate
                            and avg_rate >= self.min_avg_yaw_rate
                        )
                        if is_genuine_turn:
                            label = "LEFT" if accum_deg > 0 else "RIGHT"
                            confidence = min(0.95, 0.75 + min(0.20, abs_accum / 60.0 * 0.20))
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

                # Advance index: if counter-steering occurred, resume from where the opposite
                # steering began so that immediate turns/U-turns in the reverse direction are not skipped.
                if first_counter_j is not None:
                    i = max(first_counter_j, i + 1)
                else:
                    i = max(last_active_j + 1, i + 1)
            else:
                i += 1

        # Pass 2: Merge chained / multi-phase turns in the same direction into a single U-turn
        # (e.g. right turn followed closely by another right turn that together reverse heading)
        if len(events) < 2:
            return events

        merged = []
        skip_next = False
        for k in range(len(events)):
            if skip_next:
                skip_next = False
                continue
            ev1 = events[k]
            if k + 1 < len(events):
                ev2 = events[k + 1]
                t_gap = ev2["start_time"] - ev1["end_time"]
                same_dir = (ev1["label"] == ev2["label"]) or ("U_TURN" in (ev1["label"], ev2["label"]))
                deg1 = abs(ev1.get("accumulated_degrees", 0.0))
                deg2 = abs(ev2.get("accumulated_degrees", 0.0))
                comb_deg = deg1 + deg2
                comb_dur = round(ev2["end_time"] - ev1["start_time"], 2)

                if same_dir and t_gap <= 4.0 and comb_deg >= 45.0 and comb_dur <= self.max_uturn_duration:
                    merged.append({
                        "label": "U_TURN",
                        "start_time": ev1["start_time"],
                        "end_time": ev2["end_time"],
                        "duration": comb_dur,
                        "accumulated_degrees": round(comb_deg, 1),
                        "confidence": 0.95,
                        "visual_evidence": (
                            f"Multi-phase complete heading reversal accumulating {comb_deg:.1f}° "
                            f"over {comb_dur:.1f}s."
                        ),
                    })
                    skip_next = True
                    continue

            merged.append(ev1)

        return merged