import numpy as np
from src.video_loader import VideoLoader
from src.frame_extractor import FrameExtractor
from src.visual_motion import VisualMotionAnalyzer

def evaluate_turns(video_name):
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
    min_yaw_rate = 4.0
    min_peak_yaw_rate = 16.0
    min_yaw_accel = 20.0
    min_avg_yaw_rate = 6.0
    min_turn_deg = 14.0
    max_turn_deg = 75.0
    uturn_threshold_deg = 75.0
    max_turn_duration = 6.5
    min_uturn_duration = 3.5
    max_uturn_duration = 13.0

    events = []
    i = 0
    while i < n:
        rec = records[i]
        yaw_rate = rec.get("yaw_rate_dps", 0.0)

        if abs(yaw_rate) >= min_yaw_rate and not rec.get("is_stationary", False):
            turn_sign = 1 if yaw_rate > 0 else -1
            start_t = rec["timestamp"]
            accum_deg = 0.0
            peak_rate = abs(yaw_rate)
            peak_accel = abs(rec.get("yaw_accel_dps2", 0.0))
            j = i
            last_active_j = i
            pause_time = 0.0
            counter_time = 0.0
            max_pitch_accel = 0.0

            while j < n:
                r = records[j]
                if r.get("is_stationary", False):
                    pause_time += r.get("dt", 0.1)
                    if pause_time > 1.5:
                        break
                    j += 1
                    continue

                curr_rate = r.get("yaw_rate_dps", 0.0)
                curr_sign = 1 if curr_rate > 0 else -1
                accel = abs(r.get("yaw_accel_dps2", 0.0))
                p_accel = abs(r.get("pitch_accel_dps2", 0.0))
                max_pitch_accel = max(max_pitch_accel, p_accel)

                if curr_sign == turn_sign and abs(curr_rate) >= min_yaw_rate:
                    accum_deg += r.get("yaw_delta_deg", 0.0)
                    peak_rate = max(peak_rate, abs(curr_rate))
                    peak_accel = max(peak_accel, accel)
                    last_active_j = j
                    pause_time = 0.0
                    counter_time = 0.0
                elif curr_sign == turn_sign:
                    accum_deg += r.get("yaw_delta_deg", 0.0)
                    gap = r["timestamp"] - records[last_active_j]["timestamp"]
                    if gap > 1.0:
                        break
                else:
                    counter_time += r.get("dt", 0.1)
                    if counter_time > 0.8:
                        break
                j += 1

            end_t = records[last_active_j]["timestamp"]
            duration = round(end_t - start_t, 2)
            abs_accum = abs(accum_deg)

            # Suppress if this was dominated by a vertical speed bump shock rather than steering
            if duration >= 0.8 and max_pitch_accel < 120.0:
                avg_rate = abs_accum / duration if duration > 0 else 0.0

                # 1. U-Turn
                if abs_accum >= uturn_threshold_deg:
                    if min_uturn_duration <= duration <= max_uturn_duration and peak_rate >= 22.0 and avg_rate >= min_avg_yaw_rate:
                        events.append({
                            "label": "U_TURN",
                            "start_time": round(start_t, 2),
                            "end_time": round(end_t, 2),
                            "duration": duration,
                            "accum_deg": round(accum_deg, 1),
                            "peak_rate": round(peak_rate, 1),
                            "peak_accel": round(peak_accel, 1)
                        })

                # 2. Standard turn (LEFT / RIGHT)
                elif min_turn_deg <= abs_accum < max_turn_deg:
                    is_genuine_turn = (
                        duration <= max_turn_duration
                        and peak_rate >= min_peak_yaw_rate
                        and peak_accel >= min_yaw_accel
                        and avg_rate >= min_avg_yaw_rate
                    )
                    if is_genuine_turn:
                        label = "LEFT" if accum_deg > 0 else "RIGHT"
                        events.append({
                            "label": label,
                            "start_time": round(start_t, 2),
                            "end_time": round(end_t, 2),
                            "duration": duration,
                            "accum_deg": round(accum_deg, 1),
                            "peak_rate": round(peak_rate, 1),
                            "peak_accel": round(peak_accel, 1)
                        })

            i = max(j, i + 1)
        else:
            i += 1

    print(f"\nResults for {video_name}:")
    for ev in events:
        print(f"  • {ev['label']:<8} [{ev['start_time']:5.1f}s -> {ev['end_time']:5.1f}s] "
              f"dur={ev['duration']}s, accum={ev['accum_deg']}°, peak_rate={ev['peak_rate']}°/s, peak_accel={ev['peak_accel']}°/s²")

if __name__ == "__main__":
    evaluate_turns("camera16_171847.h264")
    evaluate_turns("camera.h264")
