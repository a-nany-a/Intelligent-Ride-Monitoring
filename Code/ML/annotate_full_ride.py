"""One annotated video of a WHOLE ride with every output we have.

    venv_ml/bin/python Code/ML/annotate_full_ride.py run_20261018T174914
    venv_ml/bin/python Code/ML/annotate_full_ride.py run_20261018T174914 --start 60 --seconds 30   # quick check
    xdg-open ml_outputs/demo_video/run_20261018T174914/run_20261018T174914_full.mp4

Combines Code/ML/annotate_video.py (event recognition) and Code/main.py --render-video (YOLO boxes).
The video is read once, first frame to last, and every frame gets:
  MODEL         event from the final model (IMU + GPS + video) and its confidence
  LABEL         the hand label at that moment, "match" / "differs" (labelled rides only)
  CAMERA RULES  the camera-only detectors in Code/src (stop / turn / U-turn / bump), with the tuned
                settings from models/video_detector_params.json, run on the cached optical flow
  objects       YOLO11n-seg boxes (people, cars, buses, trucks, motorcycles, bicycles, traffic lights,
                stop signs) with track IDs; detected --yolo-fps times per second and held until the
                next detection so they do not blink; counts shown in the banner
  BUMP!         flashes at every speed breaker the model finds
  bottom strip  last 10 s of speed, turning rate and vertical jolt; white line = now
All times are true sensor times from camera.pts.

Also writes, next to the video: events_model.csv, events_camera_rules.csv, objects.csv.
Needs ultralytics for the boxes (see Code/ML/README.md); --no-objects skips them.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from annotate_video import COLORS, NAMES, draw_text, label_at, strip, to_h264  # noqa: E402
from common.data import find_video, label_intervals, load_config, out_dir, read_pts  # noqa: E402
from common.features import load_flow  # noqa: E402
from predict_ride import predict  # noqa: E402

RULE_MAP = {"STRAIGHT": "straight", "STOP": "stop", "LEFT": "left_turn", "RIGHT": "right_turn",
            "U_TURN": "u_turn", "SPEED_BUMP": "speed_breaker"}
OBJ_COLORS = {"person": (255, 80, 255), "car": (255, 220, 60), "bus": (255, 220, 60), "truck": (255, 220, 60),
              "motorcycle": (60, 170, 255), "bicycle": (60, 170, 255),
              "traffic light": (60, 255, 255), "stop sign": (60, 255, 255)}
OBJ_GROUPS = [("people", {"person"}), ("vehicles", {"car", "bus", "truck"}),
              ("two-wheelers", {"motorcycle", "bicycle"}), ("signals", {"traffic light", "stop sign"})]
BANNER_H = 124


def put(img, text, org, scale, color, thick=1):
    """Plain text for the dark banner (an outline there makes the letters look doubled)."""
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def camera_rule_events(cfg, run, ride_end_s):
    """Teammate's camera-only detectors on the cached optical flow (same steps as Code/main.py)."""
    flow = load_flow(out_dir(cfg, "06_video"), run)
    if flow is None:
        return None
    teammate = Path(cfg["paths"]["teammate_code"]).resolve()
    if str(teammate) not in sys.path:
        sys.path.insert(0, str(teammate))
    from src.event_merger import EventMerger
    from src.speed_bump_detector import AdaptiveSpeedBumpDetector
    from src.stop_detector import StopDetector
    from src.turn_detector import TurnDetector

    pf = Path(cfg["paths"]["models"]) / "video_detector_params.json"
    tuned = json.load(open(pf)) if pf.exists() else {}
    stop_det = StopDetector(**tuned.get("stop", {}))
    turn_det = TurnDetector(**tuned.get("turn", {}))
    bump_det = AdaptiveSpeedBumpDetector(load_tuned=True)
    recs = flow.to_dict("records")
    k = tuned.get("yaw_scale", 1.0)
    yaws = np.array([r["yaw_rate_dps"] for r in recs])
    bias = np.zeros(len(recs))
    if tuned.get("yaw_bias_s"):
        h = max(1, int(tuned["yaw_bias_s"] * cfg["video"]["flow_fps"] / 2))
        bias = pd.Series(yaws).rolling(2 * h + 1, center=True, min_periods=1).median().to_numpy()
    for r, b in zip(recs, bias):
        r["yaw_rate_dps"] = (r["yaw_rate_dps"] - b) * k
        r["yaw_delta_deg"] = (r["yaw_delta_deg"] - b * (r.get("dt", 0.1) or 0.1)) * k
        r["is_stationary"] = stop_det._is_stationary(r)
    raw = stop_det.detect_stops(recs) + turn_det.detect_turns(recs) + bump_det.detect_speed_bumps(recs)
    ev = EventMerger().merge_and_fill(raw, ride_end_s, recs)
    df = pd.DataFrame([dict(label=RULE_MAP.get(e["label"], e["label"].lower()), start_s=e["start_time"],
                            end_s=e["end_time"], confidence=e.get("confidence")) for e in ev])
    return df.sort_values("start_s").reset_index(drop=True) if len(df) else None


class Objects:
    """YOLO detection + IoU tracking, run every 1/fps seconds; last result is held in between."""

    def __init__(self, cfg, fps):
        teammate = Path(cfg["paths"]["teammate_code"]).resolve()
        if str(teammate) not in sys.path:
            sys.path.insert(0, str(teammate))
        import torch
        torch.set_num_threads(cfg["video"].get("torch_threads", 4))
        from src.object_detector import ObjectDetector
        from src.object_tracker import ObjectTracker
        self.det = ObjectDetector(model_path=teammate / "models" / "yolo11n-seg.pt")
        self.trk = ObjectTracker()
        self.dt = 1.0 / fps
        self.next_t = -1e9
        self.current = []
        self.rows = []

    def update(self, img, t):
        if t >= self.next_t:
            dets = self.det.detect_frame(img, timestamp=t)
            self.current = self.trk.update(dets)
            for o in self.current:
                self.rows.append(dict(sensor_time_s=round(t, 2), track_id=o.get("track_id", -1), label=o["label"],
                                      confidence=o["confidence"], x1=o["box"][0], y1=o["box"][1],
                                      x2=o["box"][2], y2=o["box"][3]))
            self.next_t = t + self.dt
        return self.current


def draw_objects(img, objs):
    for o in objs:
        x1, y1, x2, y2 = map(int, o["box"])
        y1 = max(y1, BANNER_H + 2)
        if y2 <= y1:
            continue
        col = OBJ_COLORS.get(o["label"], (255, 255, 255))
        cv2.rectangle(img, (x1, y1), (x2, y2), col, 2)
        draw_text(img, f"{o['label']} #{o.get('track_id', '')} {o['confidence']:.0%}", (x1 + 2, max(y1 + 16, BANNER_H + 18)),
                  0.45, col, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--start", type=float, default=0.0, help="video seconds to start at (default: first frame)")
    ap.add_argument("--seconds", type=float, default=None, help="clip length (default: to the last frame)")
    ap.add_argument("--model", default="event_model.pkl")
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--yolo-fps", type=float, default=5.0, help="object detections per second (default 5)")
    ap.add_argument("--no-objects", action="store_true", help="skip YOLO boxes (much faster)")
    a = ap.parse_args()
    cfg = load_config()
    run = Path(a.run.rstrip("/")).name
    vid, pts_path = find_video(cfg, run)
    if vid is None or pts_path is None:
        sys.exit(f"no camera.h264 / camera.pts for {run} under {cfg['paths']['runs_video']} (set ESW_RUNS_VIDEO)")

    print(f"[1/3] recognising events in {run} ...", flush=True)
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    ev, d, _, has_video = predict(cfg, run, bundle)
    ride = d["ride"]
    off = ride.video_offset
    if off is None:
        sys.exit("no camera<->sensor sync for this ride (run Code/DataCollector/sync_processor.py on it first)")
    ev = ev.sort_values("start_s").reset_index(drop=True)
    bumps = ev[ev.label == "speed_breaker"]
    truth = None
    if ride.labels is not None:
        truth = pd.DataFrame(label_intervals(ride.t, ride.labels), columns=["label", "start_s", "end_s"])
    print("[2/3] camera-only rule detectors ...", flush=True)
    rules = camera_rule_events(cfg, run, float(ride.t[-1]))
    if rules is None:
        print("  (no cached optical flow for this ride: CAMERA RULES line left out)")
    objects = None if a.no_objects else Objects(cfg, a.yolo_fps)

    pts = read_pts(pts_path)
    fps = 1.0 / float(np.median(np.diff(pts)))
    end = a.start + a.seconds if a.seconds else float("inf")
    n_total = int(np.sum((pts >= a.start) & (pts <= end)))
    od = out_dir(cfg, f"demo_video/{run}")
    out_path = od / f"{run}_full.mp4" if a.start == 0 and a.seconds is None else od / f"{run}_{a.start:g}s_{a.seconds or 'end'}.mp4"
    raw_path = out_path.with_suffix(".raw.mp4")
    cap = cv2.VideoCapture(str(vid))
    W, H, writer = a.width, None, None
    i, n = 0, 0
    t_start = time.time()
    print(f"[3/3] drawing {n_total} frames ({n_total / fps / 60:.1f} min of video)"
          f"{'' if objects is None else f', YOLO {a.yolo_fps:g}x per second'} ...", flush=True)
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
        t = pts[i] + off
        objs = objects.update(img, t) if objects is not None else []
        draw_objects(img, objs)

        cv2.rectangle(img, (0, 0), (W, BANNER_H), (20, 20, 20), -1)
        # the first/last 0.75 s of a ride have no full 1.5 s window: hold the nearest event
        lab, conf = label_at(ev, float(np.clip(t, ev.start_s.iat[0], ev.end_s.iat[-1])))
        put(img, f"MODEL: {NAMES.get(lab, '-')}", (14, 32), 0.85, COLORS.get(lab, (200, 200, 200)), 2)
        if conf is not None:
            put(img, f"{conf:.0%}", (W - 300, 32), 0.6, (220, 220, 220), 1)
        put(img, f"t = {t:6.1f} s", (W - 160, 32), 0.6, (220, 220, 220), 1)
        k = np.clip(np.searchsorted(ride.t, t), 0, len(ride.t) - 1)
        put(img, f"{ride.X[k, 6]:4.0f} km/h", (W - 160, 58), 0.55, (80, 220, 255), 1)
        tl, _ = label_at(truth, t)
        if tl is not None:
            same = tl == lab
            put(img, f"LABEL: {NAMES.get(tl, tl)}  ({'match' if same else 'differs'})", (14, 58), 0.55,
                      (120, 230, 120) if same else (90, 140, 255), 1)
        rl, _ = label_at(rules, t)
        if rules is not None:
            put(img, f"CAMERA RULES: {NAMES.get(rl, '-')}", (14, 84), 0.5, (200, 200, 200), 1)
        if objects is not None:
            cnt = "   ".join(f"{name} {sum(o['label'] in s for o in objs)}" for name, s in OBJ_GROUPS)
            put(img, f"OBJECTS:  {cnt}", (14, 110), 0.5, (255, 200, 255), 1)
        if len(bumps[(bumps.start_s - 0.3 <= t) & (t <= bumps.end_s + 0.5)]):
            cv2.rectangle(img, (W // 2 - 120, H // 2 - 40), (W // 2 + 120, H // 2 + 20), (60, 200, 60), 3)
            draw_text(img, "BUMP!", (W // 2 - 70, H // 2 + 5), 1.4, (60, 230, 60), 3)
        out = np.vstack([img, strip(ride, t, W)])
        # the camera drops frames: repeat this frame to cover the gap, so playback time = real time
        gap = (pts[i + 1] - pts[i]) if i + 1 < len(pts) else 1.0 / fps
        for _ in range(max(1, int(round(gap * fps)))):
            writer.write(out)
        n += 1
        i += 1
        if n % int(30 * fps) == 0:
            el = time.time() - t_start
            print(f"  {n / fps / 60:4.1f} / {n_total / fps / 60:.1f} min of video done, "
                  f"about {el / n * (n_total - n) / 60:.1f} min left", flush=True)
    cap.release()
    if writer is not None:
        writer.release()
    if n == 0:
        sys.exit("no frames written (check --start / --seconds)")
    to_h264(raw_path, out_path)
    ev.to_csv(od / "events_model.csv", index=False)
    if rules is not None:
        rules.to_csv(od / "events_camera_rules.csv", index=False)
    if objects is not None:
        pd.DataFrame(objects.rows).to_csv(od / "objects.csv", index=False)
    covered = n / max(n_total, 1)
    print(f"done: {n} of {n_total} frames ({covered:.0%}), {n / fps / 60:.1f} min, video features used: "
          f"{'yes' if has_video else 'no'}, {time.time() - t_start:.0f} s\n  -> {out_path}")


if __name__ == "__main__":
    main()
