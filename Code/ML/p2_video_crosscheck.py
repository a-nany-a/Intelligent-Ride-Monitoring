#!/usr/bin/env python3
"""Phase 2d - video cross-check + data-driven tuning of the VIDEO event detectors.

Uses the teammate's detectors in Code/src (StopDetector, TurnDetector, SpeedBumpDetector,
EventMerger - their logic is not changed) on optical-flow records stamped with TRUE frame
times (ml_outputs/06_video/<run>_flow.csv from p2_video_features.py).

Why: every threshold in those detectors was hand-picked, so each one gives "too many"
or "too few" events depending on the road. Here every threshold is chosen by comparing
with the 22 hand-labelled rides:

  1. yaw calibration   camera yaw rate is rescaled to the IMU gyro (fixes the assumed
                       70 deg field of view + lean effects, issue F3)
  2. stops             StopDetector thresholds tuned for stop-event F1
  3. turns / U-turns   TurnDetector thresholds tuned for mean F1 of left/right/u_turn
  4. speed bumps       AdaptiveSpeedBumpDetector (local-noise z-score + one detection per
                       crossing) tuned for bump F1; compared with the teammate's SpeedBumpDetector
Tuning uses TRAIN rides only; VAL and TEST rides give the honest before/after numbers.

Outputs  ml_outputs/02_prelabels/
  video_detector_report.txt   before/after precision, recall, F1 per event type
  video_ai_labels.csv         ride_id,label,start_s,end_s,confidence (all rides with video)
  imu_vs_video_agreement.csv  per ride, per class: share of labelled time the video agrees with
  disagreements.csv           where the hand label and the tuned video detector disagree
  agreement_per_class.png, bump_pr_curve.png
  Code/ML/models/video_detector_params.json  <- loaded by Code/main.py (tuned settings)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import labelled_runs, load_config, load_ride, out_dir, split_of  # noqa: E402
from common.events import event_scores, true_events  # noqa: E402
from common.features import load_flow  # noqa: E402

MAP = {"STOP": "stop", "LEFT": "left_turn", "RIGHT": "right_turn", "U_TURN": "u_turn",
       "SPEED_BUMP": "speed_breaker", "STRAIGHT": "straight"}
CLASSES = ["stop", "left_turn", "right_turn", "u_turn", "speed_breaker"]


# --------------------------------------------------------------------------- helpers
def f1(found, n_true, correct, n_pred):
    r = found / n_true if n_true else 0.0
    p = correct / n_pred if n_pred else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def to_ev(events):
    return [dict(label=MAP.get(e["label"], e["label"].lower()), start_s=e["start_time"], end_s=e["end_time"],
                 confidence=e.get("confidence", 1.0)) for e in events]


def score(rides, det_fn, cfg, classes):
    tot = {c: dict(n_true=0, n_pred=0, found=0, correct_pred=0) for c in classes}
    for d in rides:
        s = event_scores(d["true"], det_fn(d), cfg)
        for c in classes:
            for k in tot[c]:
                tot[c][k] += s[c][k]
    out = {c: f1(v["found"], v["n_true"], v["correct_pred"], v["n_pred"]) + (v,) for c, v in tot.items()}
    return out


def yaw_bias(recs, window_s):
    """Running median of the camera yaw rate (a constant offset, e.g. a tilted mount)."""
    if not window_s:
        return np.zeros(len(recs))
    y = pd.Series([r["yaw_rate_dps"] for r in recs])
    k = max(3, int(window_s * 10))
    return y.rolling(k, center=True, min_periods=1).median().to_numpy()


def calibrate_records(recs, k_yaw, stop_det=None, bias_s=0.0):
    out = []
    bias = yaw_bias(recs, bias_s)
    for r, b in zip(recs, bias):
        r = dict(r)
        dt = r.get("dt", 0.1) or 0.1
        r["yaw_rate_dps"] = (r["yaw_rate_dps"] - b) * k_yaw
        r["yaw_delta_deg"] = (r["yaw_delta_deg"] - b * dt) * k_yaw
        if stop_det is not None:
            r["is_stationary"] = stop_det._is_stationary(r)
        out.append(r)
    return out


def random_search(space, n, seed, evaluate):
    rng = np.random.default_rng(seed)
    best, best_s = None, -1.0
    defaults = {k: v[0] for k, v in space.items()}
    for i in range(n):
        p = defaults if i == 0 else {k: (type(v[0])(rng.choice(v)) if not isinstance(v[0], bool) else bool(rng.choice(v)))
                                     for k, v in space.items()}
        s = evaluate(p)
        if s > best_s:
            best, best_s = p, s
    return best, best_s


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trials", type=int, default=800, help="random-search trials per detector")
    a = ap.parse_args()
    cfg = load_config()
    sys.path.insert(0, cfg["paths"]["teammate_code"])
    from src.event_merger import EventMerger
    from src.speed_bump_detector import AdaptiveSpeedBumpDetector, SpeedBumpDetector
    from src.stop_detector import StopDetector
    from src.turn_detector import TurnDetector

    od = out_dir(cfg, "02_prelabels")
    vdir = out_dir(cfg, "06_video")
    rides = []
    for run in labelled_runs(cfg):
        flow = load_flow(vdir, run)
        if flow is None:
            continue
        ride = load_ride(cfg, run)
        recs = flow.to_dict("records")
        # IMU yaw at the flow timestamps (for calibration)
        ft = flow.timestamp.to_numpy()
        imu_yaw = np.interp(ft, ride.t, ride.X[:, 5])
        spd = np.interp(ft, ride.t, ride.X[:, 6])
        lab = ride.labels[np.clip(np.searchsorted(ride.t, ft), 0, len(ride.t) - 1)]
        rides.append(dict(run=run, split=split_of(cfg, run), vib=ride.vibration, recs=recs, ft=ft,
                          imu_yaw=imu_yaw, speed=spd, lab=lab, true=true_events(ride.t, ride.labels),
                          t_end=float(ride.t[-1])))
    train = [d for d in rides if d["split"] == "train"]
    held = [d for d in rides if d["split"] != "train"]
    print(f"{len(rides)} labelled rides with video ({len(train)} train, {len(held)} val+test)")

    # ---- 1. yaw calibration (least squares on moving samples, 1 s smoothing), train rides only
    num = den = 0.0
    for d in train:
        v = pd.Series([r["yaw_rate_dps"] for r in d["recs"]]).rolling(10, center=True, min_periods=1).mean().to_numpy()
        m = pd.Series(d["imu_yaw"]).rolling(10, center=True, min_periods=1).mean().to_numpy()
        ok = d["speed"] > 5
        num += float((v[ok] * m[ok]).sum()); den += float((v[ok] ** 2).sum())
    k_yaw = num / den if den else 1.0
    corr = np.corrcoef(np.concatenate([np.array([r["yaw_rate_dps"] for r in d["recs"]]) for d in train]),
                       np.concatenate([d["imu_yaw"] for d in train]))[0, 1]
    print(f"yaw calibration: IMU yaw = {k_yaw:.2f} x camera yaw (raw correlation {corr:.2f})")

    # ---- legacy pipeline (teammate's current defaults, true timestamps)
    def run_legacy(d, bump_cls=SpeedBumpDetector):
        recs = d["recs"]
        raw = StopDetector().detect_stops(recs) + TurnDetector().detect_turns(recs) + bump_cls().detect_speed_bumps(recs)
        return raw

    # ---- 2. stops
    stop_space = dict(max_bg_mag=[0.35, 0.2, 0.25, 0.3, 0.45, 0.6, 0.8], max_road_mag=[0.60, 0.3, 0.45, 0.8, 1.0, 1.5],
                      max_bg_mag_loose=[0.25, 0.1, 0.15, 0.2, 0.3, 0.4], min_duration_sec=[1.5, 0.8, 1.0, 2.0, 3.0],
                      merge_gap_sec=[1.5, 0.5, 1.0, 2.5, 4.0])

    def eval_stop(p):
        det = StopDetector(**p)
        return score(train, lambda d: to_ev(det.detect_stops(d["recs"])), cfg, ["stop"])["stop"][2]
    stop_p, stop_f = random_search(stop_space, a.trials, 1, eval_stop)
    stop_det = StopDetector(**stop_p)
    print(f"stop: best train F1 {stop_f:.3f} with {stop_p}")

    # ---- 3. turns / U-turns: yaw scale + yaw offset removal + thresholds searched jointly.
    # (A frame-by-frame least-squares fit gives k=%.2f but is distorted by lean and flow noise,
    #  so the scale is chosen by what detects the labelled turns best.)
    scales = [1.0, 1.5, 1.8, 2.0, 2.5, 3.0, round(k_yaw, 2)]
    biases = [0.0, 20.0, 40.0]
    variants = {}
    for sc in scales:
        for bs in biases:
            variants[(sc, bs)] = [calibrate_records(d["recs"], sc, stop_det, bs) for d in train]
    turn_space = dict(yaw_scale=scales, yaw_bias_s=biases,
                      min_yaw_rate=[3.0, 2.0, 4.0, 5.0, 6.0, 8.0], min_peak_yaw_rate=[10.0, 6.0, 8.0, 12.0, 15.0, 20.0, 25.0],
                      min_avg_yaw_rate=[4.5, 2.0, 3.0, 6.0, 8.0], min_turn_deg=[25.0, 20.0, 30.0, 35.0, 40.0, 45.0, 55.0],
                      max_turn_deg=[75.0, 100.0, 110.0, 120.0, 130.0, 140.0, 150.0], max_turn_duration=[8.0, 6.0, 10.0, 12.0, 15.0],
                      min_uturn_duration=[3.5, 2.0, 2.5, 4.5, 6.0], max_uturn_duration=[25.0, 15.0, 20.0, 30.0],
                      counter_steer_tolerance=[1.5, 0.5, 1.0, 2.0], stationary_pause_tolerance=[2.5, 1.5, 4.0, 6.0])
    tcls = ["left_turn", "right_turn", "u_turn"]

    def eval_turn(p):
        p = dict(p)
        recs = variants[(p.pop("yaw_scale"), p.pop("yaw_bias_s"))]
        det = TurnDetector(**dict(p, uturn_threshold_deg=p["max_turn_deg"]))
        s = score([dict(d, crecs=r) for d, r in zip(train, recs)], lambda d: to_ev(det.detect_turns(d["crecs"])), cfg, tcls)
        return float(np.mean([s[c][2] for c in tcls]))
    turn_p, turn_f = random_search(turn_space, a.trials, 2, eval_turn)
    k_yaw_fit = k_yaw
    k_yaw, bias_s = float(turn_p.pop("yaw_scale")), float(turn_p.pop("yaw_bias_s"))
    turn_p["uturn_threshold_deg"] = turn_p["max_turn_deg"]
    turn_det = TurnDetector(**turn_p)
    print(f"turns: best train mean F1 {turn_f:.3f} with yaw_scale={k_yaw}, yaw_bias_s={bias_s}, {turn_p}")
    for d in rides:
        d["crecs"] = calibrate_records(d["recs"], k_yaw, stop_det, bias_s)

    # ---- 4. bumps (adaptive detector; arrays precomputed once per ride)
    base = AdaptiveSpeedBumpDetector(load_tuned=False)
    for d in rides:
        d["barr"] = base.arrays(d["crecs"])
    bump_space = dict(z_thresh=[4.0] + list(np.arange(2.0, 10.01, 0.5)), refractory_sec=[2.0, 1.0, 1.5, 3.0, 4.0],
                      max_yaw_rate=[12.0, 6.0, 10.0, 15.0, 25.0, 1e6], min_road_mag=[0.8, 0.0, 0.4, 1.2, 2.0])
    bump_train = [d for d in train if not d["vib"]]

    def eval_bump(p):
        det = AdaptiveSpeedBumpDetector(load_tuned=False, **p)
        return score(bump_train, lambda d: to_ev(det.detect_from_arrays(**d["barr"])), cfg, ["speed_breaker"])["speed_breaker"][2]
    bump_p, bump_f = random_search(bump_space, a.trials, 3, eval_bump)
    bump_p = {k: float(v) for k, v in bump_p.items()}
    bump_det = AdaptiveSpeedBumpDetector(load_tuned=False, **bump_p)
    print(f"bumps: best train F1 {bump_f:.3f} with {bump_p}")

    def run_tuned(d):
        return (stop_det.detect_stops(d["recs"]) + turn_det.detect_turns(d["crecs"])
                + bump_det.detect_from_arrays(**d["barr"]))

    # ---- report: before vs after on train / val / test
    lines = ["VIDEO EVENT DETECTORS - before vs after tuning (event level)",
             "before = teammate's detectors with their current thresholds (but TRUE frame times)",
             "after  = same detectors, thresholds tuned on TRAIN rides + yaw calibrated to IMU + adaptive bump detector",
             f"a real event counts as found if a detected event of the same type overlaps it (bumps: within +-{cfg['postprocess']['bump_tolerance_s']} s)",
             f"yaw calibration: x{k_yaw:.2f} (frame-by-frame least-squares fit would give x{k_yaw_fit:.2f}), "
             f"yaw offset removal: {bias_s:.0f}s running median", ""]
    summary = {}
    for grp in ("train", "val", "test"):
        ds = [d for d in rides if d["split"] == grp]
        before = score(ds, lambda d: to_ev(run_legacy(d)), cfg, CLASSES)
        after = score(ds, lambda d: to_ev(run_tuned(d)), cfg, CLASSES)
        lines.append(f"== {grp.upper()} rides ({len(ds)})")
        lines.append(f"{'event':14s} {'real':>5s} | {'BEFORE detected':>15s} {'prec':>5s} {'recall':>6s} {'F1':>5s} | "
                     f"{'AFTER detected':>14s} {'prec':>5s} {'recall':>6s} {'F1':>5s}")
        for c in CLASSES:
            pb, rb, fb, vb = before[c]; pa, ra, fa, va = after[c]
            lines.append(f"{c:14s} {vb['n_true']:5d} | {vb['n_pred']:15d} {pb:5.2f} {rb:6.2f} {fb:5.2f} | "
                         f"{va['n_pred']:14d} {pa:5.2f} {ra:6.2f} {fa:5.2f}")
            summary.setdefault(grp, {})[c] = dict(before_f1=fb, after_f1=fa, before_n=vb["n_pred"], after_n=va["n_pred"], real=vb["n_true"])
        mb = np.mean([before[c][2] for c in CLASSES]); ma = np.mean([after[c][2] for c in CLASSES])
        lines.append(f"{'mean F1':14s} {'':5s} | {'':15s} {'':5s} {'':6s} {mb:5.2f} | {'':14s} {'':5s} {'':6s} {ma:5.2f}")
        lines.append("")
    rep = "\n".join(lines)
    print("\n" + rep)
    (od / "video_detector_report.txt").write_text(rep)

    md = Path(cfg["paths"]["models"]); md.mkdir(parents=True, exist_ok=True)
    params = dict(yaw_scale=k_yaw, yaw_bias_s=bias_s, stop=stop_p, turn=turn_p, bump=bump_p,
                  note="written by Code/ML/p2_video_crosscheck.py; tuned on train rides; loaded by Code/main.py")
    json.dump(params, open(md / "video_detector_params.json", "w"), indent=2, default=float)
    json.dump(dict(params=bump_p), open(md / "bump_detector_params.json", "w"), indent=2, default=float)

    # ---- per-ride outputs: video labels (merged timeline), agreement, disagreements
    merger = EventMerger()
    vrows, arows, drows = [], [], []
    all_runs = {d["run"]: d for d in rides}
    for run in labelled_runs(cfg) + cfg.get("unlabelled_runs", []):
        if run in all_runs:
            d = all_runs[run]
        else:
            flow = load_flow(vdir, run)
            if flow is None:
                continue
            recs = flow.to_dict("records")
            d = dict(run=run, recs=recs, crecs=calibrate_records(recs, k_yaw, stop_det, bias_s), lab=None,
                     ft=flow.timestamp.to_numpy(), t_end=float(flow.timestamp.iloc[-1]))
            d["barr"] = base.arrays(d["crecs"])
        tl = merger.merge_and_fill(run_tuned(d), d["t_end"], d["crecs"])
        for e in tl:
            vrows.append(dict(ride_id=run, label=MAP.get(e["label"], e["label"].lower()), start_s=e["start_time"],
                              end_s=e["end_time"], confidence=e.get("confidence")))
        if d["lab"] is None:
            continue
        # time-level agreement at flow timestamps
        vlab = np.full(len(d["ft"]), "straight", dtype=object)
        for e in tl:
            m = (d["ft"] >= e["start_time"]) & (d["ft"] <= e["end_time"])
            vlab[m] = MAP.get(e["label"], "straight")
        for c in ["straight"] + CLASSES:
            m = d["lab"] == c
            if m.sum():
                arows.append(dict(ride_id=run, split=split_of(cfg, run), label=c, labelled_s=round(m.sum() / 10, 1),
                                  video_agrees=round(float((vlab[m] == c).mean()), 3)))
        # disagreement stretches (>= 1.5 s, hand label != video label)
        dis = vlab != d["lab"]
        i = 0
        while i < len(dis):
            if not dis[i]:
                i += 1; continue
            j = i
            while j + 1 < len(dis) and dis[j + 1] and d["lab"][j + 1] == d["lab"][i] and vlab[j + 1] == vlab[i]:
                j += 1
            if d["ft"][j] - d["ft"][i] >= 1.5:
                r0 = d["recs"][i]
                drows.append(dict(ride_id=run, start_s=round(d["ft"][i], 1), end_s=round(d["ft"][j], 1),
                                  imu_label=d["lab"][i], video_label=vlab[i],
                                  video_time_s=round(r0["video_time_s"], 1)))
            i = j + 1
    pd.DataFrame(vrows).to_csv(od / "video_ai_labels.csv", index=False)
    ag = pd.DataFrame(arows)
    ag.to_csv(od / "imu_vs_video_agreement.csv", index=False)
    pd.DataFrame(drows).to_csv(od / "disagreements.csv", index=False)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    held_ag = ag[ag.split != "train"]
    w = held_ag.groupby("label").apply(lambda g: np.average(g.video_agrees, weights=g.labelled_s), include_groups=False)
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar(w.index, w.values); ax.set_ylim(0, 1)
    ax.set_ylabel("share of labelled time"); ax.set_title("Video detector agrees with hand label (val+test rides)")
    for i, v in enumerate(w.values):
        ax.text(i, v + .02, f"{v:.0%}", ha="center")
    fig.tight_layout(); fig.savefig(od / "agreement_per_class.png", dpi=130); plt.close(fig)

    # bump precision/recall curve (threshold sweep) - shows the too-many/too-few trade-off
    fig, ax = plt.subplots(figsize=(6, 4.5))
    for grp, ds in (("train", bump_train), ("val+test", held)):
        P_, R_ = [], []
        for z in np.arange(2.0, 10.01, 0.5):
            det = AdaptiveSpeedBumpDetector(load_tuned=False, **dict(bump_p, z_thresh=z))
            s = score(ds, lambda d: to_ev(det.detect_from_arrays(**d["barr"])), cfg, ["speed_breaker"])["speed_breaker"]
            P_.append(s[0]); R_.append(s[1])
        ax.plot(R_, P_, "o-", label=f"adaptive, threshold sweep ({grp})")
        s = score(ds, lambda d: to_ev(SpeedBumpDetector().detect_speed_bumps(d["recs"])), cfg, ["speed_breaker"])["speed_breaker"]
        ax.plot(s[1], s[0], "x", ms=12, mew=3, label=f"teammate's current detector ({grp})")
    ax.set_xlabel("recall (real bumps found)"); ax.set_ylabel("precision (detections that are real)")
    ax.set_title("Speed bumps: left/top = too few, right/bottom = too many")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.grid(alpha=.3); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(od / "bump_pr_curve.png", dpi=130); plt.close(fig)
    json.dump(summary, open(od / "video_detector_summary.json", "w"), indent=2, default=float)
    print(f"\nwrote {od}/video_detector_report.txt, video_ai_labels.csv, imu_vs_video_agreement.csv, disagreements.csv")


if __name__ == "__main__":
    main()
