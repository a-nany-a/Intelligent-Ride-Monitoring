class EventMerger:
    """
    Harmonizes, deduplicates, and compiles temporal events from
    different detectors into a clean, coherent chronological timeline.
    """
    def __init__(self, min_straight_duration=2.0):
        self.min_straight_duration = min_straight_duration

    def merge_and_fill(self, raw_events, total_duration, motion_records=None):
        """
        Merges overlapping events according to strict physical precedence:
        1. U_TURN suppresses any turns or speed bumps inside its window.
        2. STOP suppresses any motion events inside its window.
        3. SPEED_BUMP events are preserved as discrete physical crossings.
        4. STRAIGHT intervals fill the forward driving gaps.
        """
        if not raw_events:
            return [{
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

        # 2. Filter turns & bumps that fall inside or overlap U-turns / stops
        valid_turns = []
        for t in turns:
            inside_uturn = any(
                max(t["start_time"], u["start_time"] - 1.0) < min(t["end_time"], u["end_time"] + 1.0)
                for u in uturns
            )
            inside_stop = any(
                max(t["start_time"], s["start_time"] - 0.5) < min(t["end_time"], s["end_time"] + 0.5)
                for s in stops
            )
            if not inside_uturn and not inside_stop:
                valid_turns.append(t)

        valid_bumps = []
        for b in bumps:
            inside_uturn = any(
                max(b["start_time"], u["start_time"] - 1.0) < min(b["end_time"], u["end_time"] + 1.0)
                for u in uturns
            )
            inside_stop = any(
                max(b["start_time"], s["start_time"] - 0.5) < min(b["end_time"], s["end_time"] + 0.5)
                for s in stops
            )
            if not inside_uturn and not inside_stop:
                valid_bumps.append(b)

        # 3. Combine major maneuver events (stops, uturns, turns)
        major_events = sorted(stops + uturns + valid_turns, key=lambda e: e["start_time"])

        # 4. Synthesize timeline with STRAIGHT fills and discrete SPEED_BUMP events
        # SPEED_BUMPs are point/short events that happen during forward travel (or straight segments)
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
                straight_len = bump["start_time"] - gap_curr
                if straight_len >= self.min_straight_duration:
                    timeline.append({
                        "label": "STRAIGHT",
                        "start_time": round(gap_curr, 2),
                        "end_time": round(bump["start_time"], 2),
                        "duration": round(straight_len, 2),
                        "confidence": 0.92,
                        "visual_evidence": f"Forward translation with stable heading maintained for {straight_len:.1f}s."
                    })
                timeline.append(bump)
                gap_curr = max(gap_curr, bump["end_time"])

            # Remaining straight segment before the major event
            remaining_gap = gap_end - gap_curr
            if remaining_gap >= self.min_straight_duration:
                timeline.append({
                    "label": "STRAIGHT",
                    "start_time": round(gap_curr, 2),
                    "end_time": round(gap_end, 2),
                    "duration": round(remaining_gap, 2),
                    "confidence": 0.92,
                    "visual_evidence": f"Forward translation with stable heading maintained for {remaining_gap:.1f}s."
                })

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
                straight_len = bump["start_time"] - gap_curr
                if straight_len >= self.min_straight_duration:
                    timeline.append({
                        "label": "STRAIGHT",
                        "start_time": round(gap_curr, 2),
                        "end_time": round(bump["start_time"], 2),
                        "duration": round(straight_len, 2),
                        "confidence": 0.92,
                        "visual_evidence": f"Forward translation with stable heading maintained for {straight_len:.1f}s."
                    })
                timeline.append(bump)
                gap_curr = max(gap_curr, bump["end_time"])

            tail_straight = total_duration - gap_curr
            if tail_straight >= self.min_straight_duration:
                timeline.append({
                    "label": "STRAIGHT",
                    "start_time": round(gap_curr, 2),
                    "end_time": round(total_duration, 2),
                    "duration": round(tail_straight, 2),
                    "confidence": 0.92,
                    "visual_evidence": f"Forward translation with stable heading maintained for {tail_straight:.1f}s."
                })

        timeline.sort(key=lambda e: (e["start_time"], e["end_time"]))
        return timeline
