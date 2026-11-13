"""Phase 9 - full event timeline for any recorded ride.

    python Code/ML/predict_ride.py run_20261018T155402          # name of a folder in runs/ (or video runs/)
    python Code/ML/predict_ride.py run_20261004T164707 --model sensor_model.pkl

Writes ml_outputs/09_predictions/<run>/events.csv
  ride_id,label,start_s,end_s,confidence,video_time_s,heading_change_deg
and timeline.png.  Video features are used if they are cached (run p2_video_features.py
on that ride first - it is done automatically if missing and a video exists).
"""
from __future__ import annotations

import argparse
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import find_video, label_intervals, load_config, out_dir  # noqa: E402
from common.dataset import build_ride  # noqa: E402
from common.evaluate import load_dataset  # noqa: E402,F401
from common.events import heading_change, postprocess  # noqa: E402


def predict(cfg, run, bundle):
    vdir = out_dir(cfg, "06_video")
    if not (vdir / f"{run}_flow.csv").exists() and find_video(cfg, run)[0] is not None and bundle["name"].split(":")[1] != "sensor":
        print(f"[predict] computing video features for {run} (one-off, a few minutes)...")
        subprocess.run([sys.executable, str(Path(__file__).parent / "p2_video_features.py"), "--runs", run, "--workers", "1"], check=False)
    d = build_ride(cfg, run, bundle["T"])
    data = dict(X=d["Xw"], feats=d["feats"].to_numpy(np.float32), dino=d["dino_seq"], dino_mask=d["dino_mask"])
    s = data["dino_mask"].sum(1, keepdims=True)
    dm = (data["dino"] * data["dino_mask"][..., None]).sum(1) / np.maximum(s, 1)
    dm[s[:, 0] == 0] = np.nan
    data["dino_mean"] = dm
    P = bundle["model"].predict_proba(data)
    classes = bundle["classes"]
    lab = np.array(classes, dtype=object)[P.argmax(1)]
    cs = d["meta"]["centre_s"].to_numpy()
    events, post = postprocess(d["ride"], cs, lab, cfg, P.max(1))
    off = d["ride"].video_offset
    rows = []
    for e in events:
        rows.append(dict(ride_id=run, label=e["label"], start_s=round(e["start_s"], 2), end_s=round(e["end_s"], 2),
                         confidence=round(e["confidence"], 3),
                         video_time_s=round(e["start_s"] - off, 2) if off is not None else None,
                         heading_change_deg=round(heading_change(d["ride"], e["start_s"], e["end_s"], 0.0), 1)))
    return pd.DataFrame(rows), d, post, d["has_flow"]


def plot(run, ev, d, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colors = dict(straight="#cfcfcf", stop="#d62728", left_turn="#1f77b4", right_turn="#ff7f0e",
                  u_turn="#9467bd", speed_breaker="#2ca02c")
    r = d["ride"]
    fig, ax = plt.subplots(3, 1, figsize=(14, 6), sharex=True, gridspec_kw=dict(height_ratios=[2, 2, 1.2]))
    ax[0].plot(r.t, r.X[:, 6], lw=.8); ax[0].set_ylabel("speed km/h")
    ax[1].plot(r.t, r.X[:, 5], lw=.5, label="yaw rate (+ left)"); ax[1].plot(r.t, r.acc_up_hp * 50, lw=.4, alpha=.6, label="vertical accel x50")
    ax[1].legend(loc="upper right", fontsize=7)
    rows = [("predicted", [(e.label, e.start_s, e.end_s) for e in ev.itertuples()])]
    if r.labels is not None:
        rows.append(("hand label", label_intervals(r.t, r.labels)))
    for k, (name, iv) in enumerate(rows):
        for l, s, e in iv:
            ax[2].barh(k, max(e - s, 0.3), left=s, color=colors.get(l, "k"), height=.8)
    ax[2].set_yticks(range(len(rows)), [x[0] for x in rows]); ax[2].set_xlabel("time (s)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors.values()]
    ax[0].legend(handles, colors.keys(), ncol=6, fontsize=7, loc="upper left")
    fig.suptitle(run); fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--model", default="event_model.pkl")
    a = ap.parse_args()
    cfg = load_config()
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    for run in a.runs:
        run = Path(run).name
        ev, d, post, has_video = predict(cfg, run, bundle)
        tag = "" if a.model == "event_model.pkl" else "_" + a.model.replace("_model.pkl", "").replace(".pkl", "")
        od = out_dir(cfg, f"09_predictions{tag}/{run}")   # e.g. 09_predictions_video/ for --model video_model.pkl
        ev.to_csv(od / "events.csv", index=False)
        plot(run, ev, d, od / "timeline.png")
        n = ev[ev.label != "straight"].label.value_counts().to_dict()
        print(f"{run}: {len(ev)} events {n}  video={'yes' if has_video else 'NO (sensor features only)'} -> {od}/events.csv")


if __name__ == "__main__":
    main()
