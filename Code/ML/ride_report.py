"""Post-ride driving report with a 1-10 riding-quality score.

    venv_ml/bin/python Code/ML/ride_report.py runs/run_20261018T174914
    venv_ml/bin/python Code/ML/ride_report.py run_20261018T174914 --no-proximity    # skip the video gap check
    venv_ml/bin/python Code/ML/ride_report.py --check            # all labelled rides + rider-group check
    venv_ml/bin/python Code/ML/ride_report.py --rebuild-baseline # after retraining / new rides

Steps (code in common/scoring.py, settings in config.yaml -> quality):
  1. events are recognised with the trained model (same as predict_ride.py)
  2. every event is measured: braking / starting peaks, sideways g, steering jerk, jerk on straights,
     speed and jolt over speed breakers, and (from the video) the closest person / vehicle ahead
     while the rider was speeding up (common/proximity.py)
  3. each measurement is scored 1-10 (fixed limits, or compared with our recorded rides) and marked
     ok / harsh / critical
  4. scoring "safety" (default): bad events weigh more inside each measurement, categories are
     combined with fixed weights, then harsh and critical moments subtract points and critical
     moments cap the score. "hybrid" = plain averages without penalties, "relative" = old method.
The report lists every event with its time in the ride, clock time and video time.

Output: ml_outputs/10_reports/<run>/report.md, report.json, event_metrics.csv, timeline.png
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
from common.data import _raw_frame, labelled_runs, load_config, out_dir  # noqa: E402
from common.scoring import METRICS, event_metrics, ride_start_utc, score_ride, vehicle_of, write_report  # noqa: E402
from predict_ride import plot as plot_timeline, predict  # noqa: E402


def baseline_path(cfg):
    return Path(cfg["paths"]["models"]) / "quality_baseline.json"


def build_baseline(cfg, bundle):
    """All predicted events of the labelled rides (no proximity: those use fixed limits)."""
    vals = {m: [] for m in METRICS}
    byv = {}
    for run in labelled_runs(cfg):
        ev, d, _, _ = predict(cfg, run, bundle)
        em = event_metrics(d["ride"], ev.to_dict("records"), cfg)
        veh = vehicle_of(cfg, run)
        for m, g in em.groupby("metric"):
            vals[m].extend(g.value.tolist())
            if veh:
                byv.setdefault(veh, {}).setdefault(m, []).extend(g.value.tolist())
        print(f"  baseline: {run} ({len(em)} event metrics, vehicle {veh})", flush=True)
    base = dict(metrics={m: sorted(v) for m, v in vals.items()},
                by_vehicle={k: {m: sorted(v) for m, v in d.items()} for k, d in byv.items()},
                n_rides=len(labelled_runs(cfg)),
                note="all predicted events of the labelled rides; built by ride_report.py")
    json.dump(base, open(baseline_path(cfg), "w"))
    return base


def report(cfg, bundle, base, run, scoring="safety", sub="10_reports", proximity=True):
    ev, d, _, has_video = predict(cfg, run, bundle)
    ride = d["ride"]
    notes, gaps = [], None
    if proximity:
        from common.proximity import gaps_for_ride
        gaps = gaps_for_ride(cfg, run, ride.video_offset)
        if gaps is None:
            notes.append("Gaps to people/vehicles were not measured (no video, no camera sync or no ultralytics).")
    else:
        notes.append("Gaps to people/vehicles were not measured (--no-proximity).")
    em = event_metrics(ride, ev.to_dict("records"), cfg, gaps)
    res = score_ride(cfg, base, run, em, scoring)
    od = out_dir(cfg, f"{sub}/{run}")
    plot_timeline(run, ev, d, od / "timeline.png")
    try:
        raw, _ = _raw_frame(cfg, run)
        t0 = ride_start_utc(raw)
    except Exception:
        t0 = None
    write_report(cfg, od, run, ride, ev, res, has_video, t0, notes, base)
    return res, od


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*", help="run folder(s) or run names")
    ap.add_argument("--model", default="event_model.pkl")
    ap.add_argument("--rebuild-baseline", action="store_true")
    ap.add_argument("--scoring", choices=["safety", "hybrid", "relative"], help="override config quality.scoring")
    ap.add_argument("--no-proximity", action="store_true", help="skip the YOLO gap-to-people check")
    ap.add_argument("--check", action="store_true", help="score all labelled rides + rider-group check")
    a = ap.parse_args()
    cfg = load_config()
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    if a.rebuild_baseline or not baseline_path(cfg).exists():
        print("building the quality baseline from the labelled rides (one-off, ~1 min)...")
        build_baseline(cfg, bundle)
    base = json.load(open(baseline_path(cfg)))
    if "by_vehicle" not in base:
        base = build_baseline(cfg, bundle)
    scoring = a.scoring or cfg["quality"].get("scoring", "safety")
    sub = {"safety": "10_reports", "hybrid": "10_reports_hybrid", "relative": "10_reports_relative"}[scoring]
    runs = labelled_runs(cfg) if a.check else a.runs
    res = {}
    for run in runs:
        run = Path(run.rstrip("/")).name
        r, od = report(cfg, bundle, base, run, scoring, sub, proximity=not a.no_proximity)
        res[run] = r
        cs = ", ".join(f"{c} {s:.1f}" for c, s in r["cat_scores"].items())
        print(f"{run}: OVERALL {r['overall']:.1f}/10 (base {r['base_score']:.1f}, {r['n_harsh']} harsh, "
              f"{r['n_critical']} critical){' PARTIAL' if r['partial'] else ''}  ({cs})  -> {od / 'report.md'}", flush=True)
    if a.check:
        check(cfg, res, scoring, sub)


def check(cfg, res, scoring, sub):
    """All rides ranked + the experienced riders + male/female groups (benchmarking)."""
    q = cfg["quality"]
    exp = q.get("experienced_runs", [])
    male = set(q.get("riders", {}).get("male_runs", []))
    tab = pd.DataFrame([dict(run=r, overall=x["overall"], base=x["base_score"], harsh=x["n_harsh"],
                             critical=x["n_critical"], partial=x["partial"], experienced=r in exp,
                             gender="male" if r in male else "female",
                             **{f"cat_{k}": v for k, v in x["cat_scores"].items()}) for r, x in res.items()])
    tab = pd.concat([tab[~tab.partial].sort_values("overall", ascending=False),
                     tab[tab.partial].sort_values("overall", ascending=False)]).reset_index(drop=True)
    n_full = int((~tab.partial).sum())
    tab.insert(0, "rank", [str(i + 1) if not p else "-" for i, p in enumerate(tab.partial)])
    od = out_dir(cfg, sub)
    tab.to_csv(od / "all_rides_scores.csv", index=False)
    L = [f"# Score check ({scoring} scoring)", "", f"Experienced-rider rides (named by the team): {', '.join(exp)}", ""]
    for r in exp:
        if r in res:
            row = tab[tab.run == r].iloc[0]
            L.append(f"- {r}: overall {row.overall:.1f}, " + (f"rank {row['rank']}/{n_full} of the fully measured rides"
                     if not row.partial else "PARTIAL score (vibration ride) - not ranked"))
        else:
            L.append(f"- {r}: not in the labelled dataset, cannot be scored")
    full = tab[~tab.partial]
    L += ["", "Rider groups (fully measured rides only):", ""]
    for name, g in [("female", full[full.gender == "female"]), ("male", full[full.gender == "male"]),
                    ("experienced", full[full.experienced]), ("not experienced", full[~full.experienced])]:
        if len(g):
            L.append(f"- {name}: {len(g)} rides, median overall {g.overall.median():.1f}, "
                     f"harsh moments {g.harsh.sum()}, critical {g.critical.sum()}")
    L += ["", "```", tab.round(2).to_string(index=False), "```"]
    (od / "score_check.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[: L.index("```")]))


if __name__ == "__main__":
    main()
