class EventMerger:
    """
    Harmonizes, deduplicates, and compiles temporal events from
    different detectors into a coherent chronological timeline.
    """
    def __init__(self, min_straight_duration=2.0):
        self.min_straight_duration = min_straight_duration

    def merge_and_fill(self, raw_events, total_duration, motion_records=None):
        """
        Merges overlapping events according to priority, removes brief anomalies,
        and synthesizes STRAIGHT intervals for forward travel.
        """
        # Sort events by start time
        sorted_events = sorted(raw_events, key=lambda e: (e["start_time"], e["end_time"]))

        # Filter out turns that occur strictly during stops
        stop_intervals = [
            (e["start_time"], e["end_time"]) for e in sorted_events if e["label"] == "STOP"
        ]

        filtered = []
        for e in sorted_events:
            if e["label"] in ("LEFT", "RIGHT", "U_TURN"):
                # Check if turn is fully inside a stop
                inside_stop = any(
                    (e["start_time"] >= s - 0.5 and e["end_time"] <= end + 0.5)
                    for s, end in stop_intervals
                )
                if not inside_stop:
                    filtered.append(e)
            else:
                filtered.append(e)

        # Merge contiguous events with identical labels
        merged = []
        for e in filtered:
            if not merged:
                merged.append(dict(e))
                continue

            prev = merged[-1]
            if prev["label"] == e["label"] and (e["start_time"] - prev["end_time"]) <= 1.0:
                # Merge into previous event
                prev["end_time"] = max(prev["end_time"], e["end_time"])
                prev["duration"] = round(prev["end_time"] - prev["start_time"], 2)
                prev["confidence"] = round(max(prev["confidence"], e["confidence"]), 2)
            else:
                merged.append(dict(e))

        # Fill in STRAIGHT events between maneuvers
        final_timeline = []
        curr_t = 0.0

        for e in merged:
            start_t = e["start_time"]
            gap = start_t - curr_t

            if gap >= self.min_straight_duration:
                final_timeline.append({
                    "label": "STRAIGHT",
                    "start_time": round(curr_t, 2),
                    "end_time": round(start_t, 2),
                    "duration": round(gap, 2),
                    "confidence": 0.92,
                    "visual_evidence": (
                        f"Forward translation with stable heading maintained for {gap:.1f}s."
                    )
                })

            final_timeline.append(e)
            curr_t = max(curr_t, e["end_time"])

        # Remaining tail interval to end of recording
        if (total_duration - curr_t) >= self.min_straight_duration:
            final_timeline.append({
                "label": "STRAIGHT",
                "start_time": round(curr_t, 2),
                "end_time": round(total_duration, 2),
                "duration": round(total_duration - curr_t, 2),
                "confidence": 0.92,
                "visual_evidence": (
                    f"Forward translation with stable heading maintained for {total_duration - curr_t:.1f}s."
                )
            })

        # Final sort by start time
        final_timeline.sort(key=lambda x: x["start_time"])
        return final_timeline

