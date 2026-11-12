"""Phase 11 - test the trained models on the TA's IMU+GPS data (no video).

    venv_ml/bin/python Code/ML/p11_test_ta_data.py --xlsx ~/Downloads/test.xlsx [--gyro-scale 8]
    venv_ml/bin/python Code/ML/p11_test_ta_data.py --xlsx ~/Downloads/train_val_combined.xlsx --tag trainval [--gyro-scale 8]

The TA file is one sheet of ~104 Hz rows:
  Raw_Timestamp, Latitude, Longitude, Speed (km/h, 1 Hz), Ax..Az (g), Gx..Gz (deg/s),
  Label (STRAIGHT/STOP/LEFT/RIGHT/BUMP), gender, time_of_day
It is many short clips (1-112 s) glued together; a time jump > 2 s starts a new clip.

How it is tested (nothing is retrained):
  * every clip is its own short "ride";
  * the IMU mounting (which way is up / forward) is estimated once per recording session
    (date + time of day + gender) from all clips of that session, like for our own rides;
  * labels are mapped to ours: STRAIGHT->straight, STOP->stop, LEFT->left_turn,
    RIGHT->right_turn, BUMP->speed_breaker.  The TA data has no U-turn class, so a predicted
    u_turn counts as left/right by the sign of the heading change;
  * window-level metrics (same 1.5 s windows / 0.5 s stride as our test) and segment-level
    metrics (is each labelled TA segment found by a predicted event of the same class).

Output: ml_outputs/11_ta_test/
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import label_intervals, load_config, out_dir, ride_from_arrays  # noqa: E402
from common.dataset import build_ride  # noqa: E402
from common.evaluate import plot_confusion, window_metrics  # noqa: E402
from common.events import postprocess  # noqa: E402

CLASSES5 = ["straight", "stop", "left_turn", "right_turn", "speed_breaker"]
LABEL_MAP = {"STRAIGHT": "straight", "STOP": "stop", "LEFT": "left_turn", "RIGHT": "right_turn", "BUMP": "speed_breaker"}


def load_clips(xlsx: Path, gap_s: float = 2.0) -> pd.DataFrame:
    d = pd.read_excel(xlsx)
    t = d["Raw_Timestamp"].to_numpy(float)
    new = np.r_[True, (np.diff(t) > gap_s) | (np.diff(t) < 0)]
    d["clip"] = np.cumsum(new) - 1
    # date from Raw_Timestamp in IST: some rows of train_val_combined.xlsx have a broken Formatted_Timestamp
    d["date"] = (pd.to_datetime(t, unit="s") + pd.Timedelta(hours=5, minutes=30)).date.astype(str)
    d["session"] = d["date"] + "_" + d["time_of_day"].astype(str) + "_" + d["gender"].astype(str)
    d["session"] = d.groupby("clip")["session"].transform("first")     # one session per clip
    d["label"] = d["Label"].map(LABEL_MAP)
    if d["label"].isna().any():
        raise ValueError(f"unknown TA labels: {sorted(d.loc[d.label.isna(), 'Label'].unique())}")
    return d


def arrays(g: pd.DataFrame, t0: float = 0.0):
    ts = g["Raw_Timestamp"].to_numpy(float)
    ts = ts - ts[0] + t0
    return (ts, g[["Ax", "Ay", "Az"]].to_numpy(float), g[["Gx", "Gy", "Gz"]].to_numpy(float),
            g["Speed"].ffill().fillna(0).to_numpy(float), g["label"].to_numpy(object))


def session_mounting(cfg, g: pd.DataFrame):
    """Glue all clips of one session end to end and estimate orientation + vibration once."""
    parts, t0 = [], 0.0
    for _, c in g.groupby("clip", sort=True):
        a = arrays(c, t0)
        parts.append(a)
        t0 = a[0][-1] + 0.01
    ts, acc, gyr, spd, _ = (np.concatenate(x) for x in zip(*parts))
    r = ride_from_arrays(cfg, "ta_session", ts, acc, gyr, spd)
    return r.info["orientation"], r.vibration, r.info


def turn_side(ride, centre_s, ctx_s=6.0):
    a, b = np.searchsorted(ride.t, [centre_s - ctx_s / 2, centre_s + ctx_s / 2])
    b = min(b, len(ride.t) - 1)
    return "left_turn" if ride.heading[b] - ride.heading[a] > 0 else "right_turn"


def to5(ride, centres, labs):
    out = np.asarray(labs, dtype=object).copy()
    for i in np.flatnonzero(out == "u_turn"):
        out[i] = turn_side(ride, centres[i])
    return out


def segment_scores(clip_rows):
    """Per class: TA segments found by a predicted event of the same class, and predicted events that hit one."""
    res = {c: dict(n_true=0, found=0, n_pred=0, correct_pred=0) for c in CLASSES5 if c != "straight"}
    tol = 0.5
    for true_iv, pred_ev in clip_rows:
        for c in res:
            T = [(s, e) for l, s, e in true_iv if l == c]
            P = [(s, e) for l, s, e in pred_ev if l == c]
            hit = lambda a, b: min(a[1], b[1]) + tol > max(a[0], b[0]) - tol  # noqa: E731
            res[c]["n_true"] += len(T)
            res[c]["n_pred"] += len(P)
            res[c]["found"] += sum(any(hit(t, p) for p in P) for t in T)
            res[c]["correct_pred"] += sum(any(hit(p, t) for t in T) for p in P)
    return res


def run_model(cfg, d, bundle, mounts):
    T = bundle["T"]
    classes = bundle["classes"]
    rows, clip_rows, skipped = [], [], 0
    for clip, g in d.groupby("clip", sort=True):
        sess = g["session"].iloc[0]
        o, vib = mounts[sess][0], mounts[sess][1]
        ts, acc, gyr, spd, lab = arrays(g)
        if ts[-1] - ts[0] < T / cfg["signal"]["fs"] + 0.1:
            skipped += 1
            continue
        ride = ride_from_arrays(cfg, f"ta_clip{clip:03d}", ts, acc, gyr, spd, lab, video_offset=None,
                                orientation=o, vibration=vib)
        b = build_ride(cfg, ride.run, T, ride=ride)
        if not len(b["meta"]):
            skipped += 1
            continue
        data = dict(X=b["Xw"], feats=b["feats"].to_numpy(np.float32), dino=b["dino_seq"], dino_mask=b["dino_mask"])
        data["dino_mean"] = np.full((len(data["X"]), 384), np.nan, np.float32)
        P = bundle["model"].predict_proba(data)
        cs = b["meta"]["centre_s"].to_numpy()
        raw = np.array(classes, dtype=object)[P.argmax(1)]
        c2 = dict(cfg)
        c2["postprocess"] = dict(cfg["postprocess"], uturn_promote_deg=1e9)   # TA data has no U-turn class
        ev, post = postprocess(ride, cs, raw, c2, P.max(1))
        raw5, post5 = to5(ride, cs, raw), to5(ride, cs, post)
        for i in range(len(cs)):
            rows.append(dict(clip=clip, session=sess, gender=g["gender"].iloc[0], time_of_day=g["time_of_day"].iloc[0],
                             centre_s=cs[i], true=b["meta"]["label"].iloc[i], raw=raw5[i], pred=post5[i],
                             purity=b["meta"]["purity"].iloc[i], conf=P[i].max()))
        pred_ev = [(e["label"] if e["label"] != "u_turn" else turn_side(ride, (e["start_s"] + e["end_s"]) / 2),
                    e["start_s"], e["end_s"]) for e in ev]
        clip_rows.append((label_intervals(ride.t, ride.labels), pred_ev))
    return pd.DataFrame(rows), clip_rows, skipped


def report(name, W, clip_rows, skipped, od, tag):
    idx = {c: i for i, c in enumerate(CLASSES5)}
    y = W["true"].map(idx).to_numpy()
    post = window_metrics(y, W["pred"].map(idx).to_numpy(), CLASSES5)
    raw = window_metrics(y, W["raw"].map(idx).to_numpy(), CLASSES5)
    seg = segment_scores(clip_rows)
    plot_confusion(post["cm"], CLASSES5, od / f"confusion_ta_{tag}.png", f"TA data - {name}")
    lines = [f"MODEL {name} on the TA's IMU+GPS data (no video, nothing retrained)",
             f"clips used: {W["clip"].nunique()} (skipped {skipped} shorter than one window)   windows: {len(W)}", "",
             f"ACCURACY (after smoothing): {post['accuracy']:.1%}",
             f"MACRO-F1 (5 classes):       {post['macro_f1']:.3f}",
             f"raw window accuracy:        {raw['accuracy']:.1%}   macro-F1 {raw['macro_f1']:.3f}", "",
             f"{'class':15s}{'precision':>10s}{'recall':>8s}{'F1':>7s}{'windows':>9s}   TA segments found"]
    for i, c in enumerate(CLASSES5):
        s = seg.get(c)
        ss = f"{s['found']}/{s['n_true']} found, {s['n_pred'] - s['correct_pred']} false alarms" if s else "-"
        lines.append(f"{c:15s}{post['precision'][c]:10.2f}{post['recall'][c]:8.2f}{post['f1'][c]:7.2f}{int((y == i).sum()):9d}   {ss}")
    lines += ["", "confusion matrix (rows = true, cols = predicted):",
              pd.DataFrame(post["cm"], index=CLASSES5, columns=CLASSES5).to_string(), "", "by group:"]
    groups = {}
    for key in ["gender", "time_of_day", "session"]:
        for v, g in W.groupby(key):
            gy = g["true"].map(idx).to_numpy()
            m = window_metrics(gy, g["pred"].map(idx).to_numpy(), CLASSES5)
            lines.append(f"  {key}={v:28s} windows {len(g):5d}  accuracy {m['accuracy']:.1%}  macro-F1 {m['macro_f1']:.3f}")
            groups[f"{key}={v}"] = dict(windows=len(g), accuracy=m["accuracy"], macro_f1=m["macro_f1"])
    txt = "\n".join(lines)
    print(txt + "\n")
    (od / f"ta_report_{tag}.txt").write_text(txt)
    W.to_csv(od / f"ta_windows_{tag}.csv", index=False)
    return dict(name=name, accuracy=post["accuracy"], macro_f1=post["macro_f1"], raw_accuracy=raw["accuracy"],
                recall=post["recall"], precision=post["precision"], segments=seg, groups=groups,
                windows=len(W), clips=int(W["clip"].nunique()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", type=Path, default=Path("~/Downloads/test.xlsx"))
    ap.add_argument("--models", nargs="+", default=["sensor_model.pkl", "event_model.pkl"])
    ap.add_argument("--gyro-scale", type=float, default=1.0,
                    help="multiply the TA gyro by this. The TA gyro is raw/131 (MPU6050 +-250 deg/s); their turns "
                         "then come out at only 2-18 deg. If the chip was really set to +-2000 deg/s the right "
                         "factor is raw/16.4, i.e. --gyro-scale 8 (131/16.4 = 7.99), giving 20-145 deg turns.")
    ap.add_argument("--tag", default="", help="output folder suffix, e.g. 'trainval' -> ml_outputs/11_ta_test_trainval/")
    a = ap.parse_args()
    cfg = load_config()
    name = "11_ta_test" + (f"_{a.tag}" if a.tag else "")
    od = out_dir(cfg, name if a.gyro_scale == 1 else f"{name}_gyro_x{a.gyro_scale:g}")
    d = load_clips(a.xlsx.expanduser())
    d[["Gx", "Gy", "Gz"]] *= a.gyro_scale
    print(f"TA data: {len(d)} rows, {d["clip"].nunique()} clips, sessions: {d.groupby("session")["clip"].nunique().to_dict()}")
    mounts = {}
    for s, g in d.groupby("session"):
        o, vib, info = session_mounting(cfg, g)
        mounts[s] = (o, vib)
        print(f"  {s}: forward-axis fit r={o['fwd_corr']:.2f}  vibration={vib}  median |acc| moving={info['med_acc_moving_g']:.2f} g")
    summary = {}
    for fname in a.models:
        bundle = pickle.load(open(Path(cfg["paths"]["models"]) / fname, "rb"))
        W, clip_rows, skipped = run_model(cfg, d, bundle, mounts)
        summary[fname.replace(".pkl", "")] = report(bundle["name"], W, clip_rows, skipped, od, fname.replace(".pkl", ""))
    json.dump(summary, open(od / "ta_summary.json", "w"), indent=2, default=float)
    print(f"-> {od}")


if __name__ == "__main__":
    main()
