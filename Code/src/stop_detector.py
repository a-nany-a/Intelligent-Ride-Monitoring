class StopDetector:
    """
    Detects stationary vehicle periods from temporal visual motion signals.
    """
    def __init__(self, min_duration_sec=1.5, max_flow_mag=0.35):
        self.min_duration_sec = min_duration_sec
        self.max_flow_mag = max_flow_mag

    def detect_stops(self, motion_records):
        """
        Scans a chronological list of motion records and returns STOP event intervals.
        """
        stops = []
        in_stop = False
        start_t = 0.0
        magnitudes = []

        for rec in motion_records:
            t = rec["timestamp"]
            is_stat = rec.get("is_stationary", False)
            mag = rec.get("bg_mag", 0.0)

            if is_stat:
                if not in_stop:
                    in_stop = True
                    start_t = t
                    magnitudes = [mag]
                else:
                    magnitudes.append(mag)
            else:
                if in_stop:
                    duration = t - start_t
                    if duration >= self.min_duration_sec:
                        avg_mag = sum(magnitudes) / len(magnitudes)
                        # Confidence increases the lower the average flow magnitude is
                        confidence = min(0.98, max(0.60, 1.0 - (avg_mag / self.max_flow_mag) * 0.4))
                        stops.append({
                            "label": "STOP",
                            "start_time": round(start_t, 2),
                            "end_time": round(t, 2),
                            "duration": round(duration, 2),
                            "confidence": round(confidence, 2),
                            "visual_evidence": f"Zero or near-zero scene optical flow sustained for {duration:.1f}s (avg flow: {avg_mag:.2f}px)."
                        })
                    in_stop = False
                    magnitudes = []

        # Handle stop continuing until the end of video
        if in_stop and len(motion_records) > 0:
            last_t = motion_records[-1]["timestamp"]
            duration = last_t - start_t
            if duration >= self.min_duration_sec:
                avg_mag = sum(magnitudes) / len(magnitudes) if magnitudes else 0.0
                confidence = min(0.98, max(0.60, 1.0 - (avg_mag / self.max_flow_mag) * 0.4))
                stops.append({
                    "label": "STOP",
                    "start_time": round(start_t, 2),
                    "end_time": round(last_t, 2),
                    "duration": round(duration, 2),
                    "confidence": round(confidence, 2),
                    "visual_evidence": f"Zero or near-zero scene optical flow sustained for {duration:.1f}s to end of recording (avg flow: {avg_mag:.2f}px)."
                })

        return stops

