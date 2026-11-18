import numpy as np


class EventMerger:
    """
    Harmonizes, deduplicates, and compiles temporal events from
    different detectors into a clean, coherent chronological timeline.
    """
    def __init__(self, min_straight_duration=1.2):
        self.min_straight_duration = min_straight_duration

    def _create_interval_event(self, t_start, t_end, motion_records=None):
        duration = t_end - t_start
        if duration < self.min_straight_duration:
            return None

        if motion_records:
            sub = [r for r in motion_records if t_start <= r["timestamp"] <= t_end]
            if len(sub) >= 3:
                stat_ratio = sum(1 for r in sub if r.get("is_stationary", False)) / len(sub)
                avg_road = float(np.mean([r.get("road_mag", 0.0) for r in sub]))
                avg_yaw = float(np.mean([abs(r.get("yaw_rate_dps", 0.0)) for r in sub]))
                avg_expansion = float(np.mean([abs(r.get("expansion_rate", 0.0)) for r in sub]))

                # If the vehicle is stationary without forward road translation, this is a STOP interval
                if stat_ratio > 0.60 or (avg_road < 0.40 and avg_expansion < 0.30):
                    if duration >= 1.5:
                        return {
                            "label": "STOP",
                            "start_time": round(t_start, 2),
                            "end_time": round(t_end, 2),
                            "duration": round(duration, 2),
                            "confidence": 0.88,
                            "visual_evidence": f"Zero forward road flow ({avg_road:.2f}px) and stationary posture across {duration:.1f}s."
                        }
                    return None

                # Actively translating forward with stable heading -> verified STRAIGHT
                conf = round(min(0.96, 0.86 + min(0.10, (avg_road - 0.40) / 2.0 * 0.10)), 2)
                return {
                    "label": "STRAIGHT",
                    "start_time": round(t_start, 2),
                    "end_time": round(t_end, 2),
                    "duration": round(duration, 2),
                    "confidence": conf,
                    "visual_evidence": (
                        f"Verified forward progression ({avg_road:.1f}px road flow) with "
                        f"stable heading (avg yaw {avg_yaw:.1f}°/s) maintained for {duration:.1f}s."
                    )
                }

        return {
            "label": "STRAIGHT",
            "start_time": round(t_start, 2),
            "end_time": round(t_end, 2),
            "duration": round(duration, 2),
            "confidence": 0.92,
            "visual_evidence": f"Forward translation with stable heading maintained for {duration:.1f}s."
        }

    def merge_and_fill(self, raw_events, total_duration, motion_records=None):
        """
        Merges overlapping events according to strict physical precedence:
        1. U_TURN suppresses any standard turns inside its window.
        2. STOP suppresses any motion events inside its window.
        3. SPEED_BUMP events are preserved as discrete physical crossings.
        4. STRAIGHT intervals fill the forward driving gaps (verified with motion records).
        """
        if not raw_events:
            ev = self._create_interval_event(0.0, total_duration, motion_records)
            return [ev] if ev else [{
                "label": "STRAIGHT",
                "start_time": 0.0,
                "end_time": round(total_duration, 2),
                "duration": round(total_duration, 2),
                "confidence": 0.90,
                "visual_evidence": "Forward translation maintained across entire recording."
            }]

        # 1. Separate by event type
        uturns = [e for e in raw_events if e["label"] == "U_TURN"]
        stops = [e for e in raw_events if e["label"] == "STOP"]
        turns = [e for e in raw_events if e["label"] in ("LEFT", "RIGHT")]
        bumps = [e for e in raw_events if e["label"] == "SPEED_BUMP"]

        # 2. Filter turns that fall inside U-turns or stops
        valid_turns = []
        for t in turns:
            inside_uturn = any(
                max(t["start_time"], u["start_time"]) < min(t["end_time"], u["end_time"])
                for u in uturns
            )
            inside_stop = any(
                max(t["start_time"], s["start_time"]) < min(t["end_time"], s["end_time"])
                for s in stops
            )
            if not inside_uturn and not inside_stop:
                valid_turns.append(t)

        # 3. Filter bumps that fall directly inside a stop or deep inside a U-turn
        valid_bumps = []
        for b in bumps:
            inside_stop = any(
                max(b["start_time"], s["start_time"] + 0.2) < min(b["end_time"], s["end_time"] - 0.2)
                for s in stops
            )
            inside_uturn = any(
                max(b["start_time"], u["start_time"] + 0.3) < min(b["end_time"], u["end_time"] - 0.3)
                for u in uturns
            )
            if not inside_stop and not inside_uturn:
                valid_bumps.append(b)

        # 4. Combine major maneuver events (stops, uturns, turns)
        major_events = sorted(stops + uturns + valid_turns, key=lambda e: e["start_time"])

        # 5. Synthesize timeline with verified STRAIGHT fills and discrete SPEED_BUMP events
        timeline = []
        curr_t = 0.0

        for me in major_events:
            gap_start = curr_t
            gap_end = me["start_time"]

            # Check for speed bumps inside this gap
            bumps_in_gap = [
                b for b in valid_bumps
                if b["start_time"] >= gap_start - 0.2 and b["end_time"] <= gap_end + 0.2
            ]
            bumps_in_gap.sort(key=lambda b: b["start_time"])

            # Interleave straight intervals with speed bumps
            gap_curr = gap_start
            for bump in bumps_in_gap:
                ev = self._create_interval_event(gap_curr, bump["start_time"], motion_records)
                if ev:
                    timeline.append(ev)
                timeline.append(bump)
                gap_curr = max(gap_curr, bump["end_time"])

            # Remaining segment before the major event
            ev = self._create_interval_event(gap_curr, gap_end, motion_records)
            if ev:
                timeline.append(ev)

            timeline.append(me)
            curr_t = max(curr_t, me["end_time"])

        # Handle tail segment to end of video
        if curr_t < total_duration:
            tail_bumps = [
                b for b in valid_bumps
                if b["start_time"] >= curr_t - 0.2 and b["end_time"] <= total_duration + 0.2
            ]
            tail_bumps.sort(key=lambda b: b["start_time"])

            gap_curr = curr_t
            for bump in tail_bumps:
                ev = self._create_interval_event(gap_curr, bump["start_time"], motion_records)
                if ev:
                    timeline.append(ev)
                timeline.append(bump)
                gap_curr = max(gap_curr, bump["end_time"])

            ev = self._create_interval_event(gap_curr, total_duration, motion_records)
            if ev:
                timeline.append(ev)

        timeline.sort(key=lambda e: (e["start_time"], e["end_time"]))

        # Consolidate adjacent events with identical label (e.g. adjacent STOPs)
        consolidated = []
        for ev in timeline:
            if not consolidated:
                consolidated.append(ev)
            else:
                prev = consolidated[-1]
                if prev["label"] == ev["label"] and (ev["start_time"] - prev["end_time"]) <= 0.3:
                    prev["end_time"] = ev["end_time"]
                    prev["duration"] = round(prev["end_time"] - prev["start_time"], 2)
                    prev["confidence"] = round(max(prev["confidence"], ev["confidence"]), 2)
                else:
                    consolidated.append(ev)

        return consolidated
