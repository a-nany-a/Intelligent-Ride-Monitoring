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

dt = np.array([r["dt"] for r in records])
pitch = np.array([r["pitch_rate_dps"] for r in records])
pitch_jerk = np.diff(pitch) / dt[1:]
times = np.array([r["t"] for r in records])[1:]

top_jerk_indices = np.argsort(np.abs(pitch_jerk))[-30:]
print("Top 30 Pitch Jerk Spikes in camera16:")
for idx in sorted(top_jerk_indices):
    t_val = times[idx]
    j_val = pitch_jerk[idx]
    p_val = pitch[idx]
    b_val = records[idx]["bg_mag"]
    stat = records[idx]["is_stationary"]
    print(f"t={t_val:6.1f}s | jerk={j_val:+7.1f} dps^2 | pitch={p_val:+6.1f} dps | bg_mag={b_val:5.2f} | stat={stat}")
