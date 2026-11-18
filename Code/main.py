import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import cv2
import numpy as np

from config import (
    DEFAULT_MOTION_FPS,
    DEFAULT_OBJECT_FPS,
    OUTPUTS_DIR,
    YOLO_MODEL_PATH
)
from src.video_loader import VideoLoader
from src.frame_extractor import FrameExtractor
from src.visual_motion import VisualMotionAnalyzer
from src.turn_detector import TurnDetector
from src.stop_detector import StopDetector
from src.speed_bump_detector import SpeedBumpDetector, AdaptiveSpeedBumpDetector
from src.event_merger import EventMerger
from src.object_detector import ObjectDetector
from src.object_tracker import ObjectTracker
from src.depth_analyzer import DepthAnalyzer
from src.ride_quality_analyzer import RideQualityAnalyzer


def parse_args():
    parser = argparse.ArgumentParser(
        description="General-purpose video event and road object detection pipeline."
    )
    parser.add_argument(
        "--video",
        type=str,
        default="camera.h264",
        help="Path to input video (.h264, .mp4, .mkv, etc.)"
    )
    parser.add_argument(
        "--fps",
        type=float,
        default=None,
        help="Optional override for video FPS (defaults to probed metadata)"
    )
    parser.add_argument(
        "--motion-fps",
        type=float,
        default=DEFAULT_MOTION_FPS,
        help=f"Sampling FPS for optical flow and motion dynamics (default: {DEFAULT_MOTION_FPS})"
    )
    parser.add_argument(
        "--object-fps",
        type=float,
        default=DEFAULT_OBJECT_FPS,
        help=f"Sampling FPS for YOLO object detection (default: {DEFAULT_OBJECT_FPS})"
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(OUTPUTS_DIR),
        help="Directory to save output CSVs, JSON, and annotated video"
    )
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=None,
        help="Optional limit on video duration to process"
    )
    parser.add_argument(
        "--pts",
        type=str,
        default=None,
        help="camera.pts file -> use TRUE frame times (fixes drift from dropped frames)"
    )
    parser.add_argument(
        "--legacy-bumps",
        action="store_true",
        help="use the original fixed-threshold speed bump detector"
    )
    parser.add_argument(
        "--untuned",
        action="store_true",
        help="ignore ML/models/video_detector_params.json (use the hand-picked thresholds)"
    )
    parser.add_argument(
        "--render-video",
        action="store_true",
        help="Render annotated video with event banners and tracked object bounding boxes"
    )
    parser.add_argument(
        "--depth-overlay",
        action="store_true",
        help="Save depth-colourised frames to outputs/depth_frames/ alongside annotated video"
    )
    return parser.parse_args()


def run_pipeline(video_path, fps=None, motion_fps=10.0, object_fps=2.0, output_dir="outputs", max_seconds=None, render_video=False,
                 pts_path=None, legacy_bumps=False, untuned=False, depth_overlay=False):
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 65)
    print("🚗 ROAD VIDEO EVENT DETECTION & MULTI-OBJECT PIPELINE")
    print("=" * 65)

    # 1. Video Loading & Specifications
    loader = VideoLoader(video_path, override_fps=fps)
    res_w, res_h = loader.resolution
    print(f"Video Source: {video_path}")
    print(f"Format:       {res_w}x{res_h} @ {loader.fps:.1f} FPS")

    # 2. Extractors & Analyzers
    pts_s = None
    if pts_path:
        pts_s = np.array([float(x) for x in open(pts_path).read().split("\n")[1:] if x.strip()]) / 1000.0
        print(f"Timing:       true frame times from {pts_path} ({len(pts_s)} frames)")
    motion_extractor = FrameExtractor(loader, target_fps=motion_fps, pts_s=pts_s)
    motion_analyzer = VisualMotionAnalyzer()
    depth_analyzer = DepthAnalyzer(use_midas=False)   # offline-safe: optical-flow divergence proxy
    print(f"Depth mode:   {'MiDaS DPT-Small' if depth_analyzer.use_midas else 'optical-flow divergence proxy (offline)'}")
    # Thresholds tuned against the hand-labelled rides (Code/ML/p2_video_crosscheck.py)
    tuned = {}
    params_file = PROJECT_ROOT / "ML" / "models" / "video_detector_params.json"
    if params_file.exists() and not untuned:
        tuned = json.load(open(params_file))
        print(f"Detectors:    tuned thresholds from {params_file.name} (yaw scale {tuned.get('yaw_scale', 1.0):.2f})")
    turn_detector = TurnDetector(**tuned.get("turn", {}))
    stop_detector = StopDetector(**tuned.get("stop", {}))
    if legacy_bumps:
        bump_detector = SpeedBumpDetector()
    else:
        bump_detector = AdaptiveSpeedBumpDetector(**tuned.get("bump", {}))
    event_merger = EventMerger()

    print(f"Sampling:     Motion @ {motion_extractor.actual_sampled_fps:.1f} FPS")

    # 3. Stage 1: Visual Motion Analysis
    print("\n[Stage 1/3] Extracting optical flow & camera dynamics...")
    start_time = time.time()

    prev_gray = None
    prev_frame = None
    prev_t = None
    motion_records = []
    depth_records = []
    total_processed_time = 0.0

    for t, f_idx, frame in motion_extractor.stream_frames(max_seconds=max_seconds):
        gray = motion_analyzer.preprocess(frame)
        if prev_gray is not None:
            dt = t - prev_t
            rec = motion_analyzer.compute_step(prev_gray, gray, dt)
            rec["timestamp"] = round(t, 2)
            rec["frame_idx"] = f_idx
            motion_records.append(rec)
            total_processed_time = t

            # Depth analysis — inline, reusing the same grayscale frames
            _, depth_metrics = depth_analyzer.compute_depth(frame, prev_gray, gray)
            depth_metrics["timestamp"] = round(t, 2)
            depth_records.append(depth_metrics)

        prev_gray = gray
        prev_frame = frame
        prev_t = t

    motion_elapsed = time.time() - start_time
    print(f"✓ Analyzed {len(motion_records)} temporal steps ({total_processed_time:.1f}s of video) in {motion_elapsed:.1f}s.")

    # 4. Stage 2: Event Detection (Turn, Stop, Bump, Merge)
    print("\n[Stage 2/3] Detecting driving events across temporal timeline...")
    if tuned:
        # rescale camera yaw to real heading change and use the tuned stationary test
        k = tuned.get("yaw_scale", 1.0)
        bias = np.zeros(len(motion_records))
        if tuned.get("yaw_bias_s"):   # remove constant camera yaw offset (running median)
            yaws = np.array([r["yaw_rate_dps"] for r in motion_records])
            h = max(1, int(tuned["yaw_bias_s"] * motion_fps / 2))
            bias = np.array([np.median(yaws[max(0, i - h): i + h + 1]) for i in range(len(yaws))])
        for rec, b in zip(motion_records, bias):
            rec["yaw_rate_dps"] = (rec["yaw_rate_dps"] - b) * k
            rec["yaw_delta_deg"] = (rec["yaw_delta_deg"] - b * rec.get("dt", 0.1)) * k
            rec["is_stationary"] = stop_detector._is_stationary(rec)
    stops = stop_detector.detect_stops(motion_records)
    turns = turn_detector.detect_turns(motion_records)
    bumps = bump_detector.detect_speed_bumps(motion_records)

    raw_events = stops + turns + bumps
    final_events = event_merger.merge_and_fill(raw_events, total_processed_time, motion_records)

    print(f"✓ Events detected: {len(final_events)}")
    for ev in final_events:
        print(f"  • {ev['label']:<10} [{ev['start_time']:6.1f}s -> {ev['end_time']:6.1f}s] "
              f"(conf: {ev['confidence']:.2f}) - {ev['visual_evidence']}")

    # 4b. Ride Quality Analysis
    print("\n[Stage 2b] Computing riding quality scores...")
    rq_analyzer = RideQualityAnalyzer()
    ride_scores = rq_analyzer.compute_scores(motion_records, depth_records, bumps)
    if ride_scores:
        avg_score = np.mean([s["riding_quality_score"] for s in ride_scores])
        worst = min(ride_scores, key=lambda s: s["riding_quality_score"])
        best  = max(ride_scores, key=lambda s: s["riding_quality_score"])
        print(f"✓ Riding quality: {len(ride_scores)} windows | "
              f"avg={avg_score:.1f} | "
              f"best={best['riding_quality_score']:.1f} @ {best['timestamp']:.1f}s | "
              f"worst={worst['riding_quality_score']:.1f} @ {worst['timestamp']:.1f}s")
    else:
        print("✓ Ride quality: no windows computed (video too short?).")

    # 5. Stage 3: Object Detection & Tracking
    print("\n[Stage 3/3] Running YOLO object detection and tracking...")
    obj_extractor = FrameExtractor(loader, target_fps=object_fps, pts_s=pts_s)
    detector = ObjectDetector(model_path=YOLO_MODEL_PATH)
    tracker = ObjectTracker()

    tracked_objects = []
    obj_start = time.time()

    for t, f_idx, frame in obj_extractor.stream_frames(max_seconds=max_seconds):
        dets = detector.detect_frame(frame, timestamp=t)
        tracked = tracker.update(dets)
        tracked_objects.extend(tracked)

    obj_elapsed = time.time() - obj_start
    print(f"✓ Tracked {len(tracked_objects)} object instances across time in {obj_elapsed:.1f}s.")

    # 6. Save Outputs
    events_json_path = out_dir / "events.json"
    with open(events_json_path, "w") as f:
        json.dump(final_events, f, indent=4)

    events_csv_path = out_dir / "events.csv"
    with open(events_csv_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["label", "start_time", "end_time", "duration", "confidence", "visual_evidence"]
        )
        writer.writeheader()
        for ev in final_events:
            writer.writerow({
                "label": ev["label"],
                "start_time": ev["start_time"],
                "end_time": ev["end_time"],
                "duration": ev.get("duration", round(ev["end_time"] - ev["start_time"], 2)),
                "confidence": ev["confidence"],
                "visual_evidence": ev["visual_evidence"]
            })

    objects_csv_path = out_dir / "objects.csv"
    with open(objects_csv_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["timestamp", "track_id", "label", "confidence", "x1", "y1", "x2", "y2"]
        )
        writer.writeheader()
        for obj in tracked_objects:
            box = obj.get("box", [0, 0, 0, 0])
            writer.writerow({
                "timestamp": obj["timestamp"],
                "track_id": obj.get("track_id", -1),
                "label": obj["label"],
                "confidence": obj["confidence"],
                "x1": box[0],
                "y1": box[1],
                "x2": box[2],
                "y2": box[3]
            })

    # Also duplicate into Code root for compatibility with existing tests
    with open(PROJECT_ROOT / "events.json", "w") as f:
        json.dump(final_events, f, indent=4)
    with open(PROJECT_ROOT / "events.csv", "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["label", "start_time", "end_time", "duration", "confidence", "visual_evidence"]
        )
        writer.writeheader()
        for ev in final_events:
            writer.writerow({
                "label": ev["label"],
                "start_time": ev["start_time"],
                "end_time": ev["end_time"],
                "duration": ev.get("duration", round(ev["end_time"] - ev["start_time"], 2)),
                "confidence": ev["confidence"],
                "visual_evidence": ev["visual_evidence"]
            })

    # Save ride quality CSV (outputs/ and root)
    rq_fields = [
        "timestamp", "window_start", "window_end",
        "riding_quality_score", "quality_label",
        "smoothness_score", "road_texture_score", "proximity_score",
        "speed_bumps_in_window",
        "pitch_rate_std", "yaw_rate_std",
        "avg_road_depth_std", "min_forward_clearance",
    ]
    rq_csv_path = out_dir / "ride_quality.csv"
    with open(rq_csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rq_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ride_scores)
    with open(PROJECT_ROOT / "ride_quality.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rq_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ride_scores)

    print("\n" + "=" * 65)
    print("📊 EXECUTION SUMMARY & ARTIFACTS GENERATED")
    print("=" * 65)
    print(f"Saved: {events_json_path}")
    print(f"Saved: {events_csv_path}")
    print(f"Saved: {objects_csv_path}")
    print(f"Saved: {rq_csv_path}")
    if ride_scores:
        avg_q = np.mean([s["riding_quality_score"] for s in ride_scores])
        print(f"\n🏍️  Overall Riding Quality: {avg_q:.1f}/100  ({RideQualityAnalyzer._quality_label(avg_q)})")

    # Optional Video Annotation
    if render_video:
        print("\nRendering annotated video...")
        render_annotated_video(loader, final_events, tracked_objects, out_dir / "annotated.mp4", max_seconds, pts_s)

    print("\nPipeline finished successfully! ✨")


def render_annotated_video(loader, events, tracked_objects, out_path, max_seconds=None, pts_s=None):
    """
    Renders an annotated output MP4 overlaying detected events and object boxes.
    """
    cap = loader.open()
    fps = loader.fps
    if pts_s is not None and len(pts_s) > 10:
        # real camera rate from the timestamps (the probed fps can be wrong for raw .h264)
        fps = 1.0 / float(np.median(np.diff(pts_s)))
    w, h = loader.resolution
    out_w = min(w, 960)                       # half-size output keeps the file small
    out_h = int(round(h * out_w / w / 2) * 2)
    scale = out_w / w
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(str(out_path), fourcc, fps, (out_w, out_h))

    # Index tracked objects by frame timestamp bucket (approx 0.5s)
    obj_by_time = {}
    for obj in tracked_objects:
        t_key = round(obj["timestamp"], 1)
        obj_by_time.setdefault(t_key, []).append(obj)

    frame_idx = 0
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        # true frame time when camera.pts is given (frame_idx / fps drifts on long rides)
        t = float(pts_s[frame_idx]) if pts_s is not None and frame_idx < len(pts_s) else frame_idx / fps
        if max_seconds and t > max_seconds:
            break

        # Find active event
        active_event = None
        for ev in events:
            if ev["start_time"] <= t <= ev["end_time"]:
                active_event = ev
                break

        # Overlay Event HUD Banner
        label = active_event["label"] if active_event else "UNKNOWN"
        color = (0, 255, 0)
        if label == "STOP":
            color = (0, 0, 255)
        elif label == "SPEED_BUMP":
            color = (0, 215, 255)
        elif label == "U_TURN":
            color = (255, 0, 128)
        elif "TURN" in label or label in ("LEFT", "RIGHT"):
            color = (255, 165, 0)

        # Top banner
        cv2.rectangle(frame, (20, 20), (520, 90), (0, 0, 0), -1)
        cv2.rectangle(frame, (20, 20), (520, 90), color, 3)
        cv2.putText(
            frame,
            f"EVENT: {label}",
            (35, 65),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            color,
            3
        )
        cv2.putText(
            frame,
            f"Time: {t:5.1f}s",
            (380, 65),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 255),
            2
        )

        # Draw objects near this timestamp
        t_key = round(t, 1)
        for obj in obj_by_time.get(t_key, []):
            x1, y1, x2, y2 = map(int, obj["box"])
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
            cv2.putText(
                frame,
                f"{obj['label']} #{obj.get('track_id', '')}",
                (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 255),
                2
            )

        out.write(cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA) if scale < 1 else frame)
        frame_idx += 1

    cap.release()
    out.release()
    print(f"✓ Saved annotated video to {out_path}")


if __name__ == "__main__":
    args = parse_args()
    run_pipeline(
        video_path=args.video,
        fps=args.fps,
        motion_fps=args.motion_fps,
        object_fps=args.object_fps,
        output_dir=args.output_dir,
        max_seconds=args.max_seconds,
        render_video=args.render_video,
        pts_path=args.pts,
        legacy_bumps=args.legacy_bumps,
        untuned=args.untuned,
        depth_overlay=args.depth_overlay,
    )
