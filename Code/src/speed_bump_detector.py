import cv2
import numpy as np

class SpeedBumpDetector:
    """
    Detects short vertical camera-pitch transients that contain
    a direction reversal, while rejecting sustained vibration.
    """

    def __init__(
        self,
        min_pitch_rate=8.0,
        min_reverse_rate=3.0,
        max_response_duration=1.5,
        merge_window_sec=1.0,
        max_bump_duration=2.5
    ):
        self.min_pitch_rate = min_pitch_rate
        self.min_reverse_rate = min_reverse_rate
        self.max_response_duration = max_response_duration
        self.merge_window_sec = merge_window_sec
        self.max_bump_duration = max_bump_duration

    def detect_speed_bumps(self, motion_records):
        records = [
            r for r in motion_records
            if not r.get("is_stationary", False)
        ]

        candidates = []
        n = len(records)

        # Search for a strong pitch movement followed by
        # a movement in the opposite direction.
        for i in range(n):
            first = records[i]
            first_rate = float(first.get("pitch_rate_dps", 0.0))

            if abs(first_rate) < self.min_pitch_rate:
                continue

            start_time = float(first["timestamp"])

            for j in range(i + 1, n):
                second = records[j]
                second_time = float(second["timestamp"])

                elapsed = second_time - start_time

                if elapsed > self.max_response_duration:
                    break

                second_rate = float(
                    second.get("pitch_rate_dps", 0.0)
                )

                # Require an actual reversal of vertical motion.
                if (
                    first_rate * second_rate < 0
                    and abs(second_rate) >= self.min_reverse_rate
                ):
                    peak_rate = max(
                        abs(first_rate),
                        abs(second_rate)
                    )

                    candidates.append({
                        "timestamp": start_time,
                        "end_timestamp": second_time,
                        "peak_rate": peak_rate
                    })
                    break

        if not candidates:
            return []

        # Merge responses close together, such as front and rear
        # axle movement over the same road hump.
        groups = []
        current = [candidates[0]]

        for candidate in candidates[1:]:
            gap = (
                candidate["timestamp"]
                - current[-1]["end_timestamp"]
            )

            total_duration = (
                candidate["end_timestamp"]
                - current[0]["timestamp"]
            )

            if (
                gap <= self.merge_window_sec
                and total_duration <= self.max_bump_duration
            ):
                current.append(candidate)
            else:
                groups.append(current)
                current = [candidate]

        groups.append(current)

        events = []

        for group in groups:
            start = group[0]["timestamp"]
            end = max(c["end_timestamp"] for c in group)
            duration = end - start

            if duration > self.max_bump_duration:
                continue

            peak = max(c["peak_rate"] for c in group)

            confidence = min(
                0.85,
                0.55 + peak / 50.0
            )

            events.append({
                "label": "SPEED_BUMP",
                "start_time": round(max(0, start - 0.2), 2),
                "end_time": round(end + 0.2, 2),
                "duration": round(end - start + 0.4, 2),
                "confidence": round(confidence, 2),
                "visual_evidence": (
                    f"Short vertical pitch transient followed by "
                    f"direction reversal. Peak rate: {peak:.1f} deg/s."
                )
            })

        return events
