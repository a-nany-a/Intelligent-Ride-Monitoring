"""Phase 2d / 6a - decode every ride ONCE and cache two kinds of video features,
both stamped with TRUE frame times (camera.pts -> sensor elapsed_s, fixes F1/P2):

  ml_outputs/06_video/<run>_flow.csv    teammate's optical-flow motion records (10 fps)
                                        (yaw/pitch rate, flow magnitudes, stationary flag)
  ml_outputs/06_video/<run>_dino.npz    frozen DINOv2-small CLS embeddings (5 fps, 384-d)

Usage:
    python Code/ML/p2_video_features.py            # all labelled + unlabelled runs
    python Code/ML/p2_video_features.py --runs run_20261018T155402 --no-dino
Already-cached runs are skipped (use --force to redo).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import load_config, labelled_runs, find_video, read_pts, out_dir, video_offset_s, _raw_frame  # noqa: E402


def _offset(cfg, run):
    try:
        raw, _ = _raw_frame(cfg, run)
        return video_offset_s(cfg, run, raw)
    except FileNotFoundError:
        return video_offset_s(cfg, run, None)


def process_run(args):
    cfg, run, do_dino, force = args
    import cv2
    cv2.setNumThreads(2)
    sys.path.insert(0, cfg["paths"]["teammate_code"])
    from src.visual_motion import VisualMotionAnalyzer   # teammate's code, unchanged

    vdir = out_dir(cfg, "06_video")
    f_flow, f_dino = vdir / f"{run}_flow.csv", vdir / f"{run}_dino.npz"
    need_flow = force or not f_flow.exists()
    need_dino = do_dino and (force or not f_dino.exists())
    if not (need_flow or need_dino):
        return run, "cached"
    vid, pts_path = find_video(cfg, run)
    if vid is None or pts_path is None:
        return run, "no video"
    off = _offset(cfg, run)
    if off is None:
        return run, "no camera<->sensor sync (skipped)"
    pts = read_pts(pts_path)

    model = None
    if need_dino:
        import torch
        torch.set_num_threads(cfg["video"]["torch_threads"])
        from transformers import AutoModel
        model = AutoModel.from_pretrained(cfg["video"]["dino_model"]).eval()
        mean = np.array([0.485, 0.456, 0.406], np.float32)
        std = np.array([0.229, 0.224, 0.225], np.float32)
        W, H = cfg["video"]["dino_size"]

    vma = VisualMotionAnalyzer(hfov_deg=cfg["video"]["hfov_deg"])
    cap = cv2.VideoCapture(str(vid))
    flow_dt = 1.0 / cfg["video"]["flow_fps"]
    dino_dt = 1.0 / cfg["video"]["dino_fps"]
    next_flow, next_dino = 0.0, 0.0
    prev_gray, prev_t = None, None
    recs, dino_t, dino_e, batch, batch_t = [], [], [], [], []

    def flush():
        import torch
        x = np.stack(batch).astype(np.float32) / 255.0
        x = (x - mean) / std
        x = torch.from_numpy(x).permute(0, 3, 1, 2)
        with torch.no_grad():
            e = model(pixel_values=x).pooler_output.numpy()
        dino_e.append(e.astype(np.float16))
        dino_t.extend(batch_t)
        batch.clear(); batch_t.clear()

    i = 0
    t0 = time.time()
    while True:
        want_flow = need_flow and i < len(pts) and pts[i] >= next_flow - 1e-3
        want_dino = need_dino and i < len(pts) and pts[i] >= next_dino - 1e-3
        if not (want_flow or want_dino):
            if not cap.grab():
                break
            i += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        tv = pts[i] if i < len(pts) else pts[-1] + (i - len(pts) + 1) / 30.0
        if want_flow:
            gray = vma.preprocess(frame)
            if prev_gray is not None:
                r = vma.compute_step(prev_gray, gray, tv - prev_t)
                r["video_time_s"] = round(tv, 4)
                r["timestamp"] = round(tv + off, 4)     # sensor elapsed_s
                r["frame_idx"] = i
                recs.append(r)
            prev_gray, prev_t = gray, tv
            next_flow = tv + flow_dt
        if want_dino:
            rgb = cv2.cvtColor(cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            batch.append(rgb); batch_t.append(tv + off)
            if len(batch) == 32:
                flush()
            next_dino = tv + dino_dt
        i += 1
    cap.release()
    if need_dino and batch:
        flush()
    msg = f"{i} frames decoded / {len(pts)} pts"
    if need_flow:
        pd.DataFrame(recs).to_csv(f_flow, index=False)
        msg += f", {len(recs)} flow steps"
    if need_dino:
        np.savez_compressed(f_dino, t=np.asarray(dino_t), emb=np.concatenate(dino_e) if dino_e else np.zeros((0, 384)))
        msg += f", {len(dino_t)} dino frames"
    return run, msg + f" ({time.time() - t0:.0f}s)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*")
    ap.add_argument("--no-dino", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int)
    a = ap.parse_args()
    cfg = load_config()
    runs = a.runs or (labelled_runs(cfg) + cfg.get("unlabelled_runs", []))
    jobs = [(cfg, r, not a.no_dino, a.force) for r in runs]
    if not a.no_dino:   # download model once before forking
        from transformers import AutoModel
        AutoModel.from_pretrained(cfg["video"]["dino_model"])
    n = a.workers or cfg["video"]["workers"]
    with get_context("spawn").Pool(n) as pool:
        for run, msg in pool.imap_unordered(process_run, jobs):
            print(f"[video] {run}: {msg}", flush=True)


if __name__ == "__main__":
    main()
