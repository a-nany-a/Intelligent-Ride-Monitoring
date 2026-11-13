import numpy as np
from src.video_loader import VideoLoader
from src.frame_extractor import FrameExtractor
from src.visual_motion import VisualMotionAnalyzer

loader = VideoLoader("camera16_171847.h264", override_fps=30.0)
extractor = FrameExtractor(loader, target_fps=10.0)
analyzer = VisualMotionAnalyzer()

prev = None
prev_t = None
records = []
for t, idx, frame in extractor.stream_frames():
    gray = analyzer.preprocess(frame)
    if prev is not None:
        rec = analyzer.compute_step(prev, gray, t - prev_t)
        rec["t"] = t
        records.append(rec)
    prev = gray
    prev_t = t

# Check around 184s to 189s (the LEFT turn)
print("=== Window 184.0s - 188.0s (Where rider turns LEFT into stop) ===")
for r in records:
    if 184.0 <= r["t"] <= 188.0:
        print(f"t={r['t']:5.1f}s | yaw_rate={r['yaw_rate_dps']:+6.1f} | pitch_rate={r['pitch_rate_dps']:+6.1f} | bg_mag={r['bg_mag']:5.2f} | road_mag={r['road_mag']:5.2f} | stat={r['is_stationary']}")

# Sum accumulated yaw around 185.5 to 187.2
left_segs = [r for r in records if 185.5 <= r["t"] <= 187.2]
total_yaw = sum(r["yaw_delta_deg"] for r in left_segs)
print(f"Accumulated yaw in this 1.7s window: {total_yaw:.1f} deg")
