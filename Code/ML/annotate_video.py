"""Draw the event recognition onto the ride video (demo / checking labels by eye).

    venv_ml/bin/python Code/ML/annotate_video.py run_20261018T174914                    # whole ride
    venv_ml/bin/python Code/ML/annotate_video.py run_20261018T174914 --start 40 --seconds 90
    xdg-open ml_outputs/demo_video/run_20261018T174914_annotated.mp4

Unlike Code/main.py (camera-only rules), the banner here comes from the FINAL event model,
which uses IMU + GPS + video. That is what makes speed bumps reliable: a bump is a sharp
vertical jolt in the IMU even when the picture barely moves (test rides: 42 of 48 bumps found,
F1 0.84, vs 0.67 for the camera-only rules).

What the video shows:
  top banner   MODEL: <event>         final model (IMU + GPS + video), with its confidence
               LABEL: <event>         the hand label at that moment (labelled rides only)
               VIDEO RULES: <event>   the teammate's camera-only detectors (tuned), for comparison
  bottom strip last 10 s of speed (km/h), turning rate (deg/s, + = left) and vertical jolt (g);
               the white line is "now". A speed bump is the spike in the jolt trace.
  "BUMP!"      flashes for 1 s at every speed bump the model finds
Times are true sensor times (camera.pts), so the banner matches the picture on long rides too.
"""
from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import find_video, load_config, out_dir, read_pts  # noqa: E402
from predict_ride import predict  # noqa: E402

COLORS = {  # BGR
    "straight": (170, 170, 170), "stop": (60, 60, 230), "left_turn": (230, 140, 40),
    "right_turn": (40, 160, 250), "u_turn": (200, 80, 200), "speed_breaker": (60, 200, 60),
}
NAMES = {"straight": "STRAIGHT", "stop": "STOP", "left_turn": "LEFT TURN", "right_turn": "RIGHT TURN",
         "u_turn": "U-TURN", "speed_breaker": "SPEED BREAKER"}


def label_at(intervals, t):
    """intervals: DataFrame label,start_s,end_s(,confidence) sorted by start -> (label, conf) at time t."""
    if intervals is None or not len(intervals):
        return None, None
    i = np.searchsorted(intervals.start_s.to_numpy(), t, side="right") - 1
    if i < 0 or t > intervals.end_s.iat[i]:
        return None, None
    conf = intervals.confidence.iat[i] if "confidence" in intervals else None
    return intervals.label.iat[i], conf


def draw_text(img, text, org, scale, color, thick=2):
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 3, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def strip(ride, t, W, H=130, span=10.0):
    """Last `span` seconds of speed / yaw rate / vertical jolt, 'now' at the right third."""
    panel = np.full((H, W, 3), 25, np.uint8)
    t0, t1 = t - span * 0.7, t + span * 0.3
    a, b = np.searchsorted(ride.t, [t0, t1])
    if b - a < 5:
        return panel
    tt = ride.t[a:b]
    x = ((tt - t0) / (t1 - t0) * (W - 1)).astype(np.int32)
    rows = [("speed km/h", ride.X[a:b, 6], 0, 40, (80, 220, 255)),
            ("turn deg/s", ride.X[a:b, 5], -60, 60, (255, 170, 80)),
            ("jolt g", ride.acc_up_hp[a:b], -1.5, 1.5, (90, 230, 90))]
    h = H // 3
    for k, (name, v, lo, hi, col) in enumerate(rows):
        y0 = k * h
        cv2.line(panel, (0, y0 + h - 1), (W, y0 + h - 1), (60, 60, 60), 1)
        y = (y0 + h - 4 - (np.clip(v, lo, hi) - lo) / (hi - lo) * (h - 8)).astype(np.int32)
        cv2.polylines(panel, [np.stack([x, y], 1)], False, col, 1, cv2.LINE_AA)
        draw_text(panel, name, (6, y0 + 16), 0.45, col, 1)
    xn = int((t - t0) / (t1 - t0) * (W - 1))
    cv2.line(panel, (xn, 0), (xn, H), (255, 255, 255), 1)
    return panel


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--start", type=float, default=0.0, help="seconds into the video to start")
    ap.add_argument("--seconds", type=float, default=None, help="length of the clip (default: to the end)")
    ap.add_argument("--model", default="event_model.pkl")
    ap.add_argument("--width", type=int, default=960)
    a = ap.parse_args()
    cfg = load_config()
    run = Path(a.run.rstrip("/")).name
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    vid, pts_path = find_video(cfg, run)
    if vid is None or pts_path is None:
        sys.exit(f"no camera.h264 / camera.pts for {run} under {cfg['paths']['runs_video']} (set ESW_RUNS_VIDEO)")

    print(f"[annotate] recognising events in {run} ...", flush=True)
    ev, d, _, has_video = predict(cfg, run, bundle)
    ride = d["ride"]
    off = ride.video_offset
    if off is None:
        sys.exit("no camera<->sensor sync for this ride (run Code/DataCollector/sync_processor.py on it first)")
    ev = ev.sort_values("start_s").reset_index(drop=True)
    bumps = ev[ev.label == "speed_breaker"]
    truth = None
    if ride.labels is not None:
        from common.data import label_intervals
        truth = pd.DataFrame(label_intervals(ride.t, ride.labels), columns=["label", "start_s", "end_s"])
    rules = None
    f = Path(cfg["paths"]["outputs"]) / "02_prelabels" / "video_ai_labels.csv"
    if f.exists():
        r = pd.read_csv(f)
        r = r[r.ride_id == run].sort_values("start_s").reset_index(drop=True)
        rules = r if len(r) else None

    pts = read_pts(pts_path)
    fps = 1.0 / float(np.median(np.diff(pts)))
    cap = cv2.VideoCapture(str(vid))
    W = a.width
    H = None
    od = out_dir(cfg, "demo_video")
    out_path = od / f"{run}_annotated.mp4"
    raw_path = od / f"{run}_annotated_raw.mp4"   # OpenCV writes old MPEG-4; converted to H.264 at the end
    writer = None
    end = a.start + a.seconds if a.seconds else float("inf")
    i, n_written = 0, 0
    while True:
        if i < len(pts) and pts[i] < a.start:
            if not cap.grab():
                break
            i += 1
            continue
        ok, frame = cap.read()
        if not ok or i >= len(pts) or pts[i] > end:
            break
        if H is None:
            H = int(round(frame.shape[0] * W / frame.shape[1] / 2) * 2)
            writer = cv2.VideoWriter(str(raw_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H + 130))
        img = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
        t = pts[i] + off                       # sensor time of this frame
        lab, conf = label_at(ev, t)
        # banner
        cv2.rectangle(img, (0, 0), (W, 92), (20, 20, 20), -1)
        col = COLORS.get(lab, (200, 200, 200))
        draw_text(img, f"MODEL: {NAMES.get(lab, '-')}", (14, 34), 0.9, col, 2)
        if conf is not None:
            draw_text(img, f"{conf:.0%}", (W - 250, 34), 0.6, (220, 220, 220), 1)
        draw_text(img, f"t = {t:6.1f} s", (W - 150, 34), 0.6, (220, 220, 220), 1)
        tl, _ = label_at(truth, t)
        if tl is not None:
            ok_ = "match" if tl == lab else "differs"
            draw_text(img, f"LABEL: {NAMES.get(tl, tl)}  ({ok_})", (14, 62), 0.55,
                      (120, 230, 120) if tl == lab else (90, 140, 255), 1)
        rl, _ = label_at(rules, t)
        if rl is not None:
            draw_text(img, f"VIDEO RULES: {NAMES.get(rl, rl)}", (14, 84), 0.5, (200, 200, 200), 1)
        # bump flash
        near = bumps[(bumps.start_s - 0.3 <= t) & (t <= bumps.end_s + 0.5)]
        if len(near):
            cv2.rectangle(img, (W // 2 - 120, H // 2 - 40), (W // 2 + 120, H // 2 + 20), (60, 200, 60), 3)
            draw_text(img, "BUMP!", (W // 2 - 70, H // 2 + 5), 1.4, (60, 230, 60), 3)
        writer.write(np.vstack([img, strip(ride, t, W)]))
        n_written += 1
        i += 1
        if n_written % 900 == 0:
            print(f"  {n_written / fps:5.0f} s of video written", flush=True)
    cap.release()
    if writer is not None:
        writer.release()
    if n_written == 0:
        sys.exit("no frames written (check --start / --seconds)")
    to_h264(raw_path, out_path)
    print(f"[annotate] {n_written} frames ({n_written / fps:.0f} s), video features used: {'yes' if has_video else 'no'} "
          f"-> {out_path}")


def to_h264(src, dst):
    """Re-encode to H.264 so it plays in browsers, VLC, phones and on any laptop (and is ~10x smaller)."""
    import subprocess
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        Path(src).replace(dst)
        print("  (imageio-ffmpeg not installed: kept the MPEG-4 file; browsers may not play it)")
        return
    r = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)])
    if r.returncode == 0:
        Path(src).unlink()
    else:
        Path(src).replace(dst)
        print("  (H.264 conversion failed: kept the MPEG-4 file)")


if __name__ == "__main__":
    main()
