"""Phase 8 - live event recognition with a ring buffer.

Replay a recorded ride as if it were live (no riding needed - good for the demo):
    python Code/ML/stream_infer.py --replay run_20261018T174914            # as fast as possible
    python Code/ML/stream_infer.py --replay run_20261018T174914 --realtime # real speed

Live on the Pi (reads the existing DataCollector drivers):
    python Code/ML/stream_infer.py --live
Events are printed when they END (the classifier looks 6.5 s back so it can see the
whole turn) and appended to ml_outputs/08_stream/<run>_events.csv.
"""
from __future__ import annotations

import argparse
import subprocess
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import _raw_frame, find_video, load_config, out_dir  # noqa: E402
from common.features import load_dino, load_flow  # noqa: E402
from common.streaming import StreamClassifier  # noqa: E402


def replay(cfg, bundle, run, realtime=False):
    raw, _ = _raw_frame(cfg, run)
    raw = raw.sort_values("elapsed_s")
    sc = StreamClassifier(cfg, bundle)
    vdir = out_dir(cfg, "06_video")
    if bundle["name"].split(":")[1] != "sensor":
        if load_flow(vdir, run) is None:
            vid, _ = find_video(cfg, run)
            if vid is None:
                print(f"  (no video found for {run} in {cfg['paths']['runs_video']} - check ESW_RUNS_VIDEO; using sensors only)")
            else:
                print(f"[replay] computing video features for {run} (one-off, a few minutes, then cached)...", flush=True)
                subprocess.run([sys.executable, str(Path(__file__).parent / "p2_video_features.py"), "--runs", run], check=False)
        sc.set_video(load_flow(vdir, run), load_dino(vdir, run))
        if sc.flow is None:
            print("  (video features could not be computed for this ride; using sensors only)")
    ts = raw.elapsed_s.to_numpy(); acc = raw[["ax_g", "ay_g", "az_g"]].to_numpy()
    gyr = raw[["gx_deg_s", "gy_deg_s", "gz_deg_s"]].to_numpy()
    spd = pd.to_numeric(raw.gps_speed_kmh, errors="coerce").ffill().fillna(0).to_numpy()
    next_step = ts[0] + 0.5
    wall0 = time.time()
    for i in range(len(ts)):
        sc.push_imu(ts[i], acc[i], gyr[i], spd[i])
        if ts[i] >= next_step:
            next_step += 0.5
            if realtime:
                d = (ts[i] - ts[0]) - (time.time() - wall0)
                if d > 0:
                    time.sleep(d)
            for e in sc.step(ts[i]):
                if e["label"] != "straight":
                    print(f"  [{ts[i]:7.1f}s] {e['label']:13s} {e['start_s']:7.1f}-{e['end_s']:7.1f}s "
                          f"conf {e['confidence']:.2f}  heading {e['heading_change_deg']:+.0f}°", flush=True)
    od = out_dir(cfg, "08_stream")
    pd.DataFrame(sc.events).assign(ride_id=run).to_csv(od / f"{run}_events.csv", index=False)
    lat = np.array(sc.latency_ms)
    print(f"\n{len(sc.events)} events; per-step latency median {np.median(lat):.1f} ms, p95 {np.percentile(lat, 95):.1f} ms "
          f"(one step every 0.5 s) -> {od / (run + '_events.csv')}")


def live(cfg, bundle):
    sys.path.insert(0, str(Path(cfg["paths"]["teammate_code"]) / "DataCollector"))
    from imu_driver import IMUDriver  # noqa: F401  (existing driver on the Pi)
    from gps_driver import GPSDriver  # noqa: F401
    raise SystemExit("Live mode: wire IMUDriver.read() / GPSDriver.speed into StreamClassifier.push_imu() here; "
                     "see README_ML.md section 'Live on the Pi'. Use --replay to demo.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--realtime", action="store_true")
    ap.add_argument("--model", default="event_model.pkl")
    a = ap.parse_args()
    cfg = load_config()
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    print(f"model: {bundle['name']}")
    if a.replay:
        replay(cfg, bundle, Path(a.replay).name, a.realtime)
    elif a.live:
        live(cfg, bundle)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
