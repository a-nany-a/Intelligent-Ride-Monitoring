"""What the camera sees ahead: distance and time-to-contact to people / vehicles, and road texture.

For every sampled frame (config quality.proximity.fps, default 3 per second):
  1. YOLO11n (Code/src/object_detector.py) finds people, cars, buses, trucks, motorcycles, bicycles;
     Code/src/object_tracker.py links them across frames (track IDs).
  2. Only boxes in the corridor ahead count (box overlaps the middle `corridor` share of the image width).
  3. DISTANCE from the box height (pinhole camera):
         focal length in pixels   f = (image height / 2) / tan(vertical FOV / 2)
         distance                 d = f * real height / box height in pixels
     typical real heights: person 1.7 m, car 1.5 m, bus/truck 3.0 m, motorcycle/bicycle with rider 1.6 m.
  4. TIME TO CONTACT (seconds until we reach the object at the current closing speed), only for objects
     in the PATH (box overlaps the middle `path_corridor` share of the width), two estimates:
       a) from the track:   closing speed = (d_previous - d_now) / dt,  TTC = d / closing speed
       b) from optical-flow divergence (the depth method in Code/src/depth_analyzer.py): an object we are
          approaching expands in the image; for an approaching surface the flow divergence is 2 / TTC, so
          TTC = 2 / (mean divergence inside the box, per second)
     TTC = median of the estimates that exist (only objects that are getting closer have a finite TTC).
  5. ROAD TEXTURE and forward clearance: computed by Code/src/depth_analyzer.py (DepthAnalyzer,
     optical-flow mode) on the same flow field, unchanged. Stored for reference only: road texture did not
     agree with the vertical vibration measured by the IMU (rank correlation 0.06), so it is not scored.
Per frame: closest person / vehicle (m), smallest person / vehicle TTC (s), road texture, clearance.
Cached in ml_outputs/06_video/<run>_scene_<fps>fps.csv (sensor time). Needs ultralytics; if it or the
video is missing, this part is skipped and the report says so.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .data import find_video, out_dir, read_pts

HEIGHT_M = {"person": 1.7, "car": 1.5, "bus": 3.0, "truck": 3.0, "motorcycle": 1.6, "bicycle": 1.6}
VEHICLES = {"car", "bus", "truck", "motorcycle", "bicycle"}
COLS = ["sensor_time_s", "person_m", "vehicle_m", "person_ttc_s", "vehicle_ttc_s", "person_path_m", "vehicle_path_m",
        "person_ttc_track_s", "person_ttc_flow_s", "road_texture", "forward_clearance"]
FLOW_W, FLOW_H = 480, 270          # same resolution as Code/src/visual_motion.py and depth_analyzer.py


def distance_m(box, label, img_h, vfov_deg):
    h = box[3] - box[1]
    if h <= 2 or label not in HEIGHT_M:
        return np.nan
    f = (img_h / 2) / np.tan(np.radians(vfov_deg / 2))
    return f * HEIGHT_M[label] / h


def divergence_per_s(flow, dt):
    """du/dx + dv/dy of the optical flow (Sobel, as in depth_analyzer.py), converted to 1/s."""
    import cv2
    u = flow[..., 0].astype(np.float32)
    v = flow[..., 1].astype(np.float32)
    div = cv2.Sobel(u, cv2.CV_32F, 1, 0, ksize=3) + cv2.Sobel(v, cv2.CV_32F, 0, 1, ksize=3)
    return div / 8.0 / dt            # the 3x3 Sobel kernel is 8 x the per-pixel derivative


def ttc_from_flow(div, box, scale):
    """2 / mean divergence in the middle of the box (looming); inf if the box is not expanding."""
    x1, y1, x2, y2 = [c * scale for c in box]
    w, h = x2 - x1, y2 - y1
    xa, xb = int(max(0, x1 + 0.2 * w)), int(min(div.shape[1], x2 - 0.2 * w))
    ya, yb = int(max(0, y1 + 0.2 * h)), int(min(div.shape[0], y2 - 0.2 * h))
    if xb - xa < 3 or yb - ya < 3:
        return np.inf
    e = float(np.median(div[ya:yb, xa:xb]))
    return 2.0 / e if e > 0.05 else np.inf


class SceneScanner:
    def __init__(self, cfg):
        teammate = Path(cfg["paths"]["teammate_code"]).resolve()
        if str(teammate) not in sys.path:
            sys.path.insert(0, str(teammate))
        import torch
        torch.set_num_threads(cfg["video"].get("torch_threads", 4))
        from src.depth_analyzer import DepthAnalyzer
        from src.object_detector import ObjectDetector
        from src.object_tracker import ObjectTracker
        self.cfg, self.pc = cfg, cfg["quality"]["proximity"]
        self.det = ObjectDetector(model_path=teammate / "models" / "yolo11n-seg.pt")
        self.trk = ObjectTracker(iou_threshold=0.2, max_age_frames=3)
        self.depth = DepthAnalyzer(use_midas=False)     # teammate's optical-flow depth, offline
        self.hist = {}                                  # track id -> (t, distance)

    def frame(self, img, prev_small_gray, small_gray, flow_dt, t):
        import cv2
        H, W = img.shape[:2]
        flow = cv2.calcOpticalFlowFarneback(prev_small_gray, small_gray, None, pyr_scale=0.5, levels=3,
                                            winsize=15, iterations=3, poly_n=5, poly_sigma=1.2, flags=0)
        small_bgr = cv2.resize(img, (FLOW_W, FLOW_H), interpolation=cv2.INTER_AREA)
        _, dm = self.depth.compute_depth(small_bgr, flow=flow)
        div = divergence_per_s(flow, flow_dt)
        lo, hi = W * (1 - self.pc.get("corridor", 0.6)) / 2, W * (1 + self.pc.get("corridor", 0.6)) / 2
        # time-to-contact only for objects IN the path (centre of the image = where we are heading);
        # objects beside the road also "loom" while we pass them, but we are not on a collision course
        plo, phi = W * (1 - self.pc.get("path_corridor", 0.3)) / 2, W * (1 + self.pc.get("path_corridor", 0.3)) / 2
        out = dict(sensor_time_s=round(t, 3), person_m=np.nan, vehicle_m=np.nan, person_ttc_s=np.inf,
                   vehicle_ttc_s=np.inf, person_ttc_track_s=np.inf, person_ttc_flow_s=np.inf,
                   road_texture=dm["road_depth_std"], forward_clearance=dm["forward_clearance"])
        for o in self.trk.update(self.det.detect_frame(img, timestamp=t)):
            lab = o["label"]
            kind = "person" if lab == "person" else ("vehicle" if lab in VEHICLES else None)
            x1, _, x2, _ = o["box"]
            if kind is None or x2 < lo or x1 > hi:
                continue
            d = distance_m(o["box"], lab, H, self.pc.get("vfov_deg", 41.0))
            if not np.isfinite(d):
                continue
            ttc_track = np.inf
            tid = o.get("track_id")
            if tid in self.hist:
                t0, d0 = self.hist[tid]
                if 0 < t - t0 <= 1.5:
                    closing = (d0 - d) / (t - t0)
                    ttc_track = d / closing if closing > 0.3 else np.inf
            self.hist[tid] = (t, d)
            ttc_flow = ttc_from_flow(div, o["box"], FLOW_W / W)
            fin = [x for x in (ttc_track, ttc_flow) if np.isfinite(x)]
            ttc = float(np.median(fin)) if fin else np.inf
            if not (d >= out[f"{kind}_m"]):
                out[f"{kind}_m"] = d
            if x2 < plo or x1 > phi:
                continue
            out[f"{kind}_ttc_s"] = min(out[f"{kind}_ttc_s"], ttc)
            out[f"{kind}_path_m"] = min(out.get(f"{kind}_path_m", np.inf), d)
            if kind == "person":
                out["person_ttc_track_s"] = min(out["person_ttc_track_s"], ttc_track)
                out["person_ttc_flow_s"] = min(out["person_ttc_flow_s"], ttc_flow)
        return out


def gaps_for_ride(cfg, run, video_offset, fps=None, width=960, video_dir=None, verbose=True):
    """Per sampled frame: distances, time-to-contact, road texture (cached). None if no video / ultralytics."""
    pc = cfg["quality"]["proximity"]
    fps = fps or pc.get("fps", 3.0)
    cache = out_dir(cfg, "06_video") / f"{run}_scene_{fps:g}fps.csv"
    if cache.exists():
        return pd.read_csv(cache)
    if video_dir is not None:
        vids = sorted(Path(video_dir).glob("*.h264"))
        vid, pts_path = (vids[0] if vids else None), Path(video_dir) / "camera.pts"
        pts_path = pts_path if pts_path.exists() else None
    else:
        vid, pts_path = find_video(cfg, run)
    if vid is None or pts_path is None or video_offset is None:
        return None
    try:
        import cv2
        sc = SceneScanner(cfg)
    except Exception as e:   # ultralytics / torch missing
        if verbose:
            print(f"  (camera scene check skipped: {e})")
        return None
    pts = read_pts(pts_path)
    lead = pc.get("flow_dt_s", 0.1)              # optical flow between this frame and one ~0.1 s earlier
    cap = cv2.VideoCapture(str(vid))
    rows, next_t, i, prev, prev_t = [], pts[0] + lead, 0, None, None
    while i < len(pts):
        if pts[i] < next_t - lead - 1e-6 or (prev is not None and pts[i] < next_t):
            if not cap.grab():
                break
            i += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        h = int(round(frame.shape[0] * width / frame.shape[1]))
        img = cv2.resize(frame, (width, h), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(cv2.resize(img, (FLOW_W, FLOW_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if prev is None:                         # the "earlier" frame of the flow pair
            prev, prev_t = g, pts[i]
        else:
            rows.append(sc.frame(img, prev, g, max(pts[i] - prev_t, 1e-3), pts[i] + video_offset))
            prev = None
            next_t = pts[i] + 1.0 / fps
            if verbose and len(rows) % int(60 * fps) == 0:
                print(f"    camera scene: {pts[i] / 60:.1f} min of video scanned", flush=True)
        i += 1
    cap.release()
    df = pd.DataFrame(rows, columns=COLS)
    df.to_csv(cache, index=False)
    return df
