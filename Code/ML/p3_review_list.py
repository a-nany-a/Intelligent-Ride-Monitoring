"""Phase 3 (light version - little review time available, H9).

Builds ONE short list of moments worth checking on video, most suspicious first:
  1. labelled U-turns whose IMU heading change is < 90 deg (probably not U-turns)
  2. labelled left/right turns that turn the OTHER way according to the gyro
  3. stretches where the trained model strongly disagrees with the hand label
     on train/val rides (cross-validated predictions are not needed for a hint list)
Each row has video_time_s = seconds into the ORIGINAL .h264 timeline (camera.pts time),
so open the video in a player that respects timestamps (e.g. mpv with the .pts, or the
BORIS-friendly mkv made by: mkvmerge -o out.mkv --timestamps 0:camera.pts camera.h264).

Output: ml_outputs/03_review/review_these.csv
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import label_intervals, labelled_runs, load_config, load_ride, out_dir  # noqa: E402
from common.events import heading_change, true_events  # noqa: E402


def main():
    cfg = load_config()
    od = out_dir(cfg, "03_review")
    rows = []
    for run in labelled_runs(cfg):
        r = load_ride(cfg, run)
        off = r.video_offset
        vt = (lambda s: round(s - off, 1)) if off is not None else (lambda s: None)
        for e in true_events(r.t, r.labels):
            dh = heading_change(r, e["start_s"], e["end_s"], 0.5)
            reason, prio = None, 9
            if e["label"] == "u_turn" and abs(dh) < 90:
                reason, prio = f"labelled U-turn but only {dh:+.0f} deg of turning", 1
            elif e["label"] == "left_turn" and dh < -20:
                reason, prio = f"labelled LEFT but gyro turns right ({dh:+.0f} deg)", 2
            elif e["label"] == "right_turn" and dh > 20:
                reason, prio = f"labelled RIGHT but gyro turns left ({dh:+.0f} deg)", 2
            elif e["label"] in ("left_turn", "right_turn") and abs(dh) >= 150:
                reason, prio = f"labelled {e['label']} but {dh:+.0f} deg - maybe a U-turn", 2
            if reason:
                rows.append(dict(priority=prio, run=run, start_s=round(e["start_s"], 1), end_s=round(e["end_s"], 1),
                                 video_time_s=vt(e["start_s"]), label=e["label"], reason=reason))
    mp = Path(cfg["paths"]["models"]) / "event_model.pkl"
    pred_dir = Path(cfg["paths"]["outputs"]) / "09_predictions"
    if mp.exists():
        for run in labelled_runs(cfg):
            f = pred_dir / run / "events.csv"
            if not f.exists():
                continue
            ev = pd.read_csv(f)
            r = load_ride(cfg, run)
            for e in ev.itertuples():
                if e.label == "straight" or e.confidence < 0.7:
                    continue
                a, b = np.searchsorted(r.t, [e.start_s, e.end_s])
                lab = pd.Series(r.labels[a:b]).value_counts()
                if len(lab) and e.label not in lab.index:
                    rows.append(dict(priority=3, run=run, start_s=e.start_s, end_s=e.end_s, video_time_s=e.video_time_s,
                                     label=lab.index[0], reason=f"model says {e.label} (conf {e.confidence:.2f})"))
    df = pd.DataFrame(rows).sort_values(["priority", "run", "start_s"])
    df.to_csv(od / "review_these.csv", index=False)
    print(df.to_string(index=False))
    print(f"\n{len(df)} items -> {od / 'review_these.csv'}")


if __name__ == "__main__":
    main()
