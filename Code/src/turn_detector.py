class TurnDetector:
    """
    Robust turn and U-turn detector using angular velocity integration,
    maneuver duration analysis, and heading reversal criteria.
    """
    def __init__(
        self,
        min_yaw_rate=3.0,           # Threshold to detect active steering
        min_turn_deg=22.0,          # Minimum degrees accumulated for standard turn
        uturn_threshold_deg=90.0,   # Heading change indicating U-turn reversal
        min_uturn_duration=5.0,     # Minimum duration in seconds for sustained U-turn
        max_uturn_duration=16.0     # Maximum realistic duration for a U-turn
    ):
        self.min_yaw_rate = min_yaw_rate
        self.min_turn_deg = min_turn_deg
        self.uturn_threshold_deg = uturn_threshold_deg
        self.min_uturn_duration = min_uturn_duration
        self.max_uturn_duration = max_uturn_duration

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

            # Check if active turning begins
            if abs(yaw_rate) >= self.min_yaw_rate and not rec.get("is_stationary", False):
                turn_sign = 1 if yaw_rate > 0 else -1
                start_t = rec["timestamp"]
                accum_deg = 0.0
                peak_rate = abs(yaw_rate)
                j = i
                last_active_j = i
                pause_time = 0.0

                while j < n:
                    r = motion_records[j]
                    if r.get("is_stationary", False):
                        # Short stationary pause mid-turn (e.g. checking traffic)
                        pause_time += r.get("dt", 0.1)
                        if pause_time > 2.0:
                            break
                        j += 1
                        continue

                    curr_rate = r.get("yaw_rate_dps", 0.0)
                    curr_sign = 1 if curr_rate > 0 else -1

                    # Continuing in turn direction
                    if curr_sign == turn_sign and abs(curr_rate) >= self.min_yaw_rate:
                        accum_deg += r.get("yaw_delta_deg", 0.0)
                        peak_rate = max(peak_rate, abs(curr_rate))
                        last_active_j = j
                        pause_time = 0.0
                    elif curr_sign == turn_sign:
                        # Low rate in same direction
                        accum_deg += r.get("yaw_delta_deg", 0.0)
                        if (r["timestamp"] - motion_records[last_active_j]["timestamp"]) > 1.5:
                            break
                    else:
                        # Minor counter-steer or turn finished
                        if (r["timestamp"] - motion_records[last_active_j]["timestamp"]) > 1.0:
                            break

                    j += 1

                end_t = motion_records[last_active_j]["timestamp"]
                duration = round(end_t - start_t, 2)
                abs_accum = abs(accum_deg)

                if duration >= 0.8:
                    # U-Turn detection: sustained large rotation reversal
                    if (abs_accum >= self.uturn_threshold_deg and 
                        duration >= self.min_uturn_duration and 
                        duration <= self.max_uturn_duration):
                        
                        confidence = min(0.98, 0.80 + min(0.18, (abs_accum - self.uturn_threshold_deg) / 40.0 * 0.18))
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
                            )
                        })
                    elif abs_accum >= self.min_turn_deg:
                        label = "LEFT" if accum_deg > 0 else "RIGHT"
                        confidence = min(0.95, 0.70 + min(0.25, abs_accum / 90.0 * 0.25))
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
                            )
                        })

                i = max(j, i + 1)
            else:
                i += 1

        return events
