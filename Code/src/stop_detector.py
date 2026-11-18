class StopDetector:
    """
    Detects stationary vehicle periods from temporal visual motion signals
    and multi-axis angular rates.

    Two-tier stationary logic
    -------------------------
    The primary signal is the background optical-flow magnitude (sky / distant
    scene). The road-region magnitude is a supporting signal.
    Both tiers require angular rotation rates (yaw, pitch) to be calm.

    We use a tiered rule:
      * STRONG_STOP : bg_mag < max_bg_mag AND road_mag < max_road_mag
        (high confidence)
      * WEAK_STOP   : bg_mag < max_bg_mag_loose
        (background alone is near-zero — road texture might be featureless or noisy)
    Both tiers must be sustained for min_duration_sec.
    """

    def __init__(
        self,
        min_duration_sec=1.5,
        # Strong-stop thresholds (both must pass)
        max_bg_mag=0.38,
        max_road_mag=0.65,
        # Weak-stop threshold (background only)
        max_bg_mag_loose=0.22,
        # Merge adjacent stops with a gap smaller than this (seconds)
        merge_gap_sec=2.5,
        **kwargs
    ):
        self.min_duration_sec  = min_duration_sec
        self.max_bg_mag        = max_bg_mag
        self.max_road_mag      = max_road_mag
        self.max_bg_mag_loose  = max_bg_mag_loose
        self.merge_gap_sec     = merge_gap_sec

    # ------------------------------------------------------------------
    def _is_stationary(self, rec):
        """Returns True if the frame looks stationary across axes and flow."""
        bg   = rec.get("bg_mag", 0.0)
        road = rec.get("road_mag", 0.0)
        yaw  = abs(rec.get("yaw_rate_dps", 0.0))
        pitch = abs(rec.get("pitch_rate_dps", 0.0))
        dy_road = abs(rec.get("dy_road", 0.0))
        expansion = abs(rec.get("expansion_rate", 0.0))

        # Vehicle cannot be stopped if actively turning or pitching
        if yaw > 3.5 or pitch > 4.0:
            return False

        # Physical zero-forward-translation check on road surface
        zero_road_translation = (road < 0.45) and (dy_road < 0.20) and (expansion < 0.35)

        strong = (bg < self.max_bg_mag) and (road < self.max_road_mag)
        weak   = (bg < self.max_bg_mag_loose)
        return strong or weak or zero_road_translation

    # ------------------------------------------------------------------
    def detect_stops(self, motion_records):
        """
        Scans a chronological list of motion records and returns STOP event
        intervals. Adjacent stop periods separated by a tiny gap are merged.
        """
        # --- Pass 1: collect raw stop segments ---
        raw_stops = []
        in_stop   = False
        start_t   = 0.0
        magnitudes = []

        for rec in motion_records:
            t   = rec["timestamp"]
            mag = rec.get("bg_mag", 0.0)

            if self._is_stationary(rec):
                if not in_stop:
                    in_stop    = True
                    start_t    = t
                    magnitudes = [mag]
                else:
                    magnitudes.append(mag)
            else:
                if in_stop:
                    duration = t - start_t
                    if duration >= self.min_duration_sec:
                        raw_stops.append((start_t, t, magnitudes[:]))
                    in_stop    = False
                    magnitudes = []

        # Handle stop continuing until the end of the recording
        if in_stop and motion_records:
            last_t   = motion_records[-1]["timestamp"]
            duration = last_t - start_t
            if duration >= self.min_duration_sec:
                raw_stops.append((start_t, last_t, magnitudes[:]))

        # --- Pass 2: merge adjacent stops separated by a tiny gap ---
        merged = []
        for seg in raw_stops:
            if merged and (seg[0] - merged[-1][1]) <= self.merge_gap_sec:
                prev = merged[-1]
                merged[-1] = (prev[0], seg[1], prev[2] + seg[2])
            else:
                merged.append(list(seg))

        # --- Pass 3: build event dicts ---
        stops = []
        for (s, e, mags) in merged:
            duration = e - s
            if duration < self.min_duration_sec:
                continue
            avg_mag    = sum(mags) / len(mags) if mags else 0.0
            confidence = min(0.98, max(0.60, 1.0 - (avg_mag / self.max_bg_mag) * 0.4))
            stops.append({
                "label":          "STOP",
                "start_time":     round(s, 2),
                "end_time":       round(e, 2),
                "duration":       round(duration, 2),
                "confidence":     round(confidence, 2),
                "visual_evidence": (
                    f"Stationary visual scene sustained across all axes for "
                    f"{duration:.1f}s (avg bg flow: {avg_mag:.2f}px)."
                ),
            })

        return stops
