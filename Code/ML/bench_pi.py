"""Phase 8 - latency / memory benchmark. Run it on the laptop AND on the Raspberry Pi 5
and paste both outputs into the report.

    python Code/ML/bench_pi.py                       # uses models/event_model.pkl
    python Code/ML/bench_pi.py --ride run_20261018T174914

Measures, per 0.5 s step of the live classifier:
  * full step (signal processing + features + model)       -> must be << 500 ms
  * optical flow per video frame (teammate's analyser, 480x270)  -> 10 fps needs < 100 ms
  * DINOv2-small per frame (only if torch is installed)
"""
from __future__ import annotations

import argparse
import os
import pickle
import platform
import resource
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import _raw_frame, labelled_runs, load_config, out_dir  # noqa: E402
from common.features import load_dino, load_flow  # noqa: E402
from common.streaming import StreamClassifier  # noqa: E402


def pct(x):
    x = np.asarray(x)
    return f"median {np.median(x):7.2f} ms   p95 {np.percentile(x, 95):7.2f} ms"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="event_model.pkl")
    ap.add_argument("--ride")
    ap.add_argument("--seconds", type=float, default=120)
    a = ap.parse_args()
    cfg = load_config()
    mp = Path(cfg["paths"]["models"]) / a.model
    bundle = pickle.load(open(mp, "rb"))
    print(f"machine: {platform.machine()} {platform.processor() or ''}  python {platform.python_version()}  cpus {os.cpu_count()}")
    print(f"model:   {bundle['name']}  file {mp.stat().st_size / 1e6:.2f} MB")

    run = a.ride or cfg["split"]["test"][-1]
    raw, _ = _raw_frame(cfg, run)
    raw = raw.sort_values("elapsed_s")
    raw = raw[raw.elapsed_s < raw.elapsed_s.iloc[0] + a.seconds]
    sc = StreamClassifier(cfg, bundle)
    vdir = out_dir(cfg, "06_video")
    sc.set_video(load_flow(vdir, run), load_dino(vdir, run))
    ts = raw.elapsed_s.to_numpy()
    acc = raw[["ax_g", "ay_g", "az_g"]].to_numpy(); gyr = raw[["gx_deg_s", "gy_deg_s", "gz_deg_s"]].to_numpy()
    spd = raw.gps_speed_kmh.ffill().fillna(0).to_numpy()
    nxt = ts[0] + 0.5
    for i in range(len(ts)):
        sc.push_imu(ts[i], acc[i], gyr[i], spd[i])
        if ts[i] >= nxt:
            nxt += 0.5
            sc.step(ts[i])
    print(f"classifier step ({len(sc.latency_ms)} steps): {pct(sc.latency_ms)}   budget 500 ms")

    import cv2
    sys.path.insert(0, cfg["paths"]["teammate_code"])
    from src.visual_motion import VisualMotionAnalyzer
    vma = VisualMotionAnalyzer()
    rng = np.random.default_rng(0)
    f1 = rng.integers(0, 255, (1080, 1920, 3), np.uint8)
    f1 = cv2.GaussianBlur(f1, (21, 21), 5)
    f2 = np.roll(f1, 3, axis=1)
    g1 = vma.preprocess(f1)
    tt = []
    for _ in range(30):
        t0 = time.perf_counter(); g2 = vma.preprocess(f2); vma.compute_step(g1, g2, 0.1); tt.append((time.perf_counter() - t0) * 1000)
    print(f"optical flow per frame (incl. resize):  {pct(tt)}   budget 100 ms at 10 fps")

    try:
        import torch
        from transformers import AutoModel
        torch.set_num_threads(4)
        m = AutoModel.from_pretrained(cfg["video"]["dino_model"]).eval()
        W, H = cfg["video"]["dino_size"]
        x = torch.randn(1, 3, H, W)
        tt = []
        with torch.no_grad():
            for _ in range(15):
                t0 = time.perf_counter(); m(pixel_values=x); tt.append((time.perf_counter() - t0) * 1000)
        print(f"DINOv2-small per frame ({W}x{H}):      {pct(tt[3:])}   budget 200 ms at 5 fps")
    except ImportError:
        print("DINOv2: torch/transformers not installed here (only needed if the chosen model uses DINOv2)")
    print(f"peak memory: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")


if __name__ == "__main__":
    main()
