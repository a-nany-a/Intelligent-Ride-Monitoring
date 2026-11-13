import numpy as np
from src.video_loader import VideoLoader
from src.frame_extractor import FrameExtractor
from src.visual_motion import VisualMotionAnalyzer

def test_bump_detection(video_name):
    loader = VideoLoader(video_name, override_fps=30.0)
    extractor = FrameExtractor(loader, target_fps=10.0)
    analyzer = VisualMotionAnalyzer()

    prev = None
    prev_t = None
    records = []
    for t, idx, frame in extractor.stream_frames():
        gray = analyzer.preprocess(frame)
        if prev is not None:
            rec = analyzer.compute_step(prev, gray, t - prev_t)
            rec["timestamp"] = t
            records.append(rec)
        prev = gray
        prev_t = t

    n = len(records)
    print(f"\n--- Testing Bumps on {video_name} ({n} records, {records[-1]['timestamp']:.1f}s) ---")

    # Sliding window of 0.4s radius (~4 frames on each side at 10 fps)
    win_radius = 4
    candidates = []

    for i in range(win_radius, n - win_radius):
        rec = records[i]
        t = rec["timestamp"]

        # Gating: must not be stationary
        if rec.get("is_stationary", False):
            continue

        # Gating: vehicle must not be turning hard
        window = records[i - win_radius : i + win_radius + 1]
        max_yaw = max(abs(w.get("yaw_rate_dps", 0.0)) for w in window)
        if max_yaw > 20.0:
            continue

        # Must have forward movement
        max_road = max(w.get("road_mag", 0.0) for w in window)
        if max_road < 0.40:
            continue

        pitch_rates = [w.get("pitch_rate_dps", 0.0) for w in window]
        pitch_accels = [abs(w.get("pitch_accel_dps2", 0.0)) for w in window]
        
        pos_peak = max(pitch_rates)
        neg_peak = min(pitch_rates)
        p2p = pos_peak - neg_peak
        max_accel = max(pitch_accels)

        # Biphasic sign change condition
        has_positive = pos_peak >= 2.0
        has_negative = neg_peak <= -2.0
        has_sign_change = any(pitch_rates[j] * pitch_rates[j + 1] < 0 for j in range(len(pitch_rates) - 1))

        # Jerk / shock condition: sharp pitch acceleration / jerk
        # P2P pitch rate >= 6.0 deg/s AND max pitch acceleration >= 35 deg/s^2
        if has_positive and has_negative and has_sign_change and p2p >= 6.5 and max_accel >= 35.0:
            candidates.append({
                "timestamp": t,
                "p2p": p2p,
                "pos_peak": pos_peak,
                "neg_peak": neg_peak,
                "max_accel": max_accel
            })

    # Cluster within 1.6s (front + rear axle)
    clusters = []
    if candidates:
        cur = [candidates[0]]
        for c in candidates[1:]:
            if c["timestamp"] - cur[-1]["timestamp"] <= 1.6:
                cur.append(c)
            else:
                clusters.append(cur)
                cur = [c]
        clusters.append(cur)

    # Minimum separation 2.2s between distinct bumps
    final_bumps = []
    for cl in clusters:
        best = max(cl, key=lambda x: x["p2p"])
        t_peak = best["timestamp"]
        if not final_bumps or (t_peak - final_bumps[-1]["peak_time"] >= 2.2):
            final_bumps.append({
                "start_time": round(max(0.0, cl[0]["timestamp"] - 0.4), 2),
                "end_time": round(cl[-1]["timestamp"] + 0.4, 2),
                "peak_time": round(t_peak, 2),
                "p2p": round(best["p2p"], 1),
                "max_accel": round(best["max_accel"], 1)
            })

    print(f"Detected {len(final_bumps)} SPEED BUMPS:")
    for b in final_bumps:
        print(f"  • SPEED_BUMP at {b['peak_time']:5.1f}s [{b['start_time']:5.1f}s -> {b['end_time']:5.1f}s] (P2P: {b['p2p']} dps, Accel: {b['max_accel']} dps^2)")

if __name__ == "__main__":
    test_bump_detection("camera16_171847.h264")
    test_bump_detection("camera.h264")
