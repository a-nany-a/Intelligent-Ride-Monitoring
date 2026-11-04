"""Post-ride driving report with a 1-10 riding-quality score.

    venv_ml/bin/python Code/ML/ride_report.py runs/run_20261018T174914
    venv_ml/bin/python Code/ML/ride_report.py run_20261018T174914 run_20261016T174457
    venv_ml/bin/python Code/ML/ride_report.py --rebuild-baseline        # after retraining / new rides

How the score works (project spec "Riding quality", ESW_progress.pdf):
  1. events are recognised with the trained model (same as predict_ride.py)
  2. for every event, objective metrics are computed from the sensors:
       smoothness      RMS jerk of forward + sideways acceleration while riding straight (g/s)
       braking         peak deceleration in the 6 s before each stop (g, from GPS speed)
       starting        peak acceleration in the 6 s after each stop (g, from GPS speed)
       turns           peak sideways acceleration (speed x yaw rate, g), entry speed (km/h),
                       steering jerk (change of yaw rate, deg/s^2)
       speed_breakers  crossing speed (km/h) and vertical jolt (g)
  3. scoring (config.yaml quality.scoring, or --scoring):
     hybrid (default)  braking, starting, turn g-force: ABSOLUTE thresholds - 10 up to the "fine"
                       limit, 1 at the "harsh" limit, linear in between. Entry speed is shown, not scored.
                       Smoothness, steering jerk and speed-breaker metrics: RELATIVE (below).
     relative          every metric RELATIVE: 10 x share of the 22-ride baseline events that were
                       rougher (10 = smoother than all, 5 = typical, 1 = rougher than all).
     Why: relative-only scoring ranked an experienced, fast-but-smooth rider 17/22 (see README section 6).
  4. category score = mean of its metric scores; overall = weighted mean (weights in config.yaml).

    venv_ml/bin/python Code/ML/ride_report.py --check     # all 22 rides + experienced-rider sanity check

Output: ml_outputs/10_reports/<run>/report.md, report.json, event_metrics.csv, timeline.png
        (relative mode: ml_outputs/10_reports_relative/)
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
from common.data import _lp, labelled_runs, load_config, out_dir  # noqa: E402
from predict_ride import plot as plot_timeline, predict  # noqa: E402

# metric name -> (category, "lower is better" True/False, unit, plain-English name)
METRICS = {
    "straight_jerk":   ("smoothness", True, "g/s", "jerkiness while riding straight"),
    "brake_peak_g":    ("braking", True, "g", "hardest slow-down before a stop"),
    "start_peak_g":    ("starting", True, "g", "hardest acceleration after a stop"),
    "turn_lat_g":      ("turns", True, "g", "sideways g-force in turns"),
    "turn_entry_kmh":  ("turns", True, "km/h", "speed going into turns"),
    "turn_steer_jerk": ("turns", True, "deg/s^2", "jerky steering in turns"),
    "bump_speed_kmh":  ("speed_breakers", True, "km/h", "speed over speed breakers"),
    "bump_jolt_g":     ("speed_breakers", True, "g", "vertical jolt over speed breakers"),
}
# unusable on the vibration rides: accelerometer clipped, gyro full of shake -> not the rider's fault
VIBRATION_UNUSABLE = {"straight_jerk", "bump_jolt_g", "turn_steer_jerk", "turn_lat_g"}

TIPS = {   # per metric; {v} = "this ride's worst vs typical"
    "straight_jerk": "Your riding on straight roads was jerkier than most rides ({v}). Keep the throttle "
                     "steady and avoid sudden speed changes.",
    "brake_peak_g": "You braked hard before stops ({v}). Start slowing down earlier and brake gradually.",
    "start_peak_g": "You pulled away from stops hard ({v}). Open the throttle gently.",
    "turn_lat_g": "Some turns were taken with high sideways g-force ({v}). Slow down before the turn.",
    "turn_entry_kmh": "You went into turns faster than most riders ({v}). Brake before the turn, not in it.",
    "turn_steer_jerk": "Your steering in turns was jerkier than most ({v}). Steer in one smooth movement.",
    "bump_speed_kmh": "You crossed speed breakers faster than most riders ({v}). Slow to walking pace "
                      "before the bump.",
    "bump_jolt_g": "You took speed breakers with a harder jolt than most riders ({v}). Slow down more "
                   "and stay relaxed on the bike.",
}


def event_metrics(ride, events, cfg):
    """One row per (event, metric)."""
    fs = cfg["signal"]["fs"]
    t, X = ride.t, ride.X
    v = _lp(X[:, 6], 0.5, fs) / 3.6                       # m/s, smooth
    a_long = np.gradient(v) * fs / 9.81                   # g, from GPS speed
    a_f, a_l = _lp(X[:, 0], 2.0, fs), _lp(X[:, 1], 2.0, fs)
    jerk = np.hypot(np.gradient(a_f), np.gradient(a_l)) * fs   # g/s
    yaw = _lp(X[:, 5], 1.5, fs)                           # deg/s
    lat_g = np.abs(v * np.radians(yaw)) / 9.81
    steer_jerk = np.abs(np.gradient(yaw) * fs)
    rows = []

    def sl(a, b):
        i, j = np.searchsorted(t, [a, b])
        return slice(max(i, 0), min(j, len(t)))

    def add(e, m, val):
        if val is not None and np.isfinite(val):
            rows.append(dict(event=e["label"], start_s=e["start_s"], end_s=e["end_s"],
                             video_time_s=e.get("video_time_s"), metric=m, value=float(val)))

    for e in events:
        s, en = e["start_s"], e["end_s"]
        if e["label"] == "straight":
            w = sl(s, en)
            mv = X[w, 6] > cfg["quality"]["min_moving_kmh"]
            if mv.sum() > 2 * fs:
                add(e, "straight_jerk", np.sqrt(np.mean(jerk[w][mv] ** 2)))
        elif e["label"] == "stop":
            w = sl(s - 6, s + 0.5)
            if w.stop > w.start:
                add(e, "brake_peak_g", max(0.0, -a_long[w].min()))
            w = sl(en - 0.5, en + 6)
            if w.stop > w.start:
                add(e, "start_peak_g", max(0.0, a_long[w].max()))
        elif e["label"] in ("left_turn", "right_turn", "u_turn"):
            w = sl(s, en)
            if w.stop > w.start:
                add(e, "turn_lat_g", lat_g[w].max())
                add(e, "turn_steer_jerk", np.sqrt(np.mean(steer_jerk[w] ** 2)))
                add(e, "turn_entry_kmh", X[sl(s - 1, s + 0.5), 6].mean())
        elif e["label"] == "speed_breaker":
            c = (s + en) / 2
            w = sl(c - 0.75, c + 0.75)
            if w.stop > w.start:
                add(e, "bump_speed_kmh", X[w, 6].mean())
                add(e, "bump_jolt_g", np.abs(ride.acc_up_hp[w]).max())
    df = pd.DataFrame(rows)
    if ride.vibration and len(df):
        df = df[~df.metric.isin(VIBRATION_UNUSABLE)]
    return df


# vibration/jerk-type signals depend on the scooter itself -> compare only within the same vehicle
VEHICLE_DEPENDENT = {"straight_jerk", "bump_jolt_g", "turn_steer_jerk", "turn_lat_g"}


def vehicle_of(cfg, run):
    date = run.replace("run_", "")[:8]
    for name, dates in cfg["quality"].get("vehicles", {}).items():
        if date in [str(d) for d in dates]:
            return name
    return None


def baseline_for(base, cfg, run, m):
    """Same-vehicle baseline for vehicle-dependent metrics (if big enough), else all rides."""
    veh = vehicle_of(cfg, run)
    if m in VEHICLE_DEPENDENT and veh:
        b = base.get("by_vehicle", {}).get(veh, {}).get(m, [])
        if len(b) >= 30:
            return b, veh
    return base["metrics"][m], "all"


def baseline_path(cfg):
    return Path(cfg["paths"]["models"]) / "quality_baseline.json"


def build_baseline(cfg, bundle):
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


def score_value(b, m, v):
    """10 x share of baseline events that were rougher (higher, since lower is better)."""
    b = np.asarray(b)
    if len(b) < 5:
        return np.nan
    worse = (b > v).mean() if METRICS[m][1] else (b < v).mean()
    return float(np.clip(10 * worse, 1, 10))


def score_absolute(v, fine, harsh):
    """10 up to `fine`, 1 at/above `harsh`, linear in between."""
    if v <= fine:
        return 10.0
    if v >= harsh:
        return 1.0
    return float(10 - 9 * (v - fine) / (harsh - fine))


def metric_mode(cfg, scoring, m):
    if scoring == "relative":
        return "relative"
    if m in cfg["quality"]["absolute"]:
        return "absolute"
    if m in cfg["quality"].get("info_only", []):
        return "info"
    return "relative"


def report(cfg, bundle, base, run, scoring="hybrid", sub="10_reports"):
    ev, d, _, has_video = predict(cfg, run, bundle)
    ride = d["ride"]
    em = event_metrics(ride, ev.to_dict("records"), cfg)
    if len(em):
        sc = []
        for m, v in zip(em.metric, em.value):
            mode = metric_mode(cfg, scoring, m)
            if mode == "absolute":
                sc.append(score_absolute(v, *cfg["quality"]["absolute"][m]))
            elif mode == "info":
                sc.append(np.nan)
            else:
                sc.append(score_value(baseline_for(base, cfg, run, m)[0], m, v))
        em["score"] = sc
        em["scoring"] = [metric_mode(cfg, scoring, m) for m in em.metric]
    else:
        em = pd.DataFrame(columns=["event", "start_s", "end_s", "video_time_s", "metric", "value", "score", "scoring"])
    cats = {}
    for m, (cat, _, unit, name) in METRICS.items():
        g = em[em.metric == m]
        if len(g) and metric_mode(cfg, scoring, m) != "info":
            cats.setdefault(cat, {})[m] = dict(score=float(g.score.mean()), median=float(g.value.median()),
                                              worst=float(g.value.max()), n=int(len(g)), unit=unit, name=name,
                                              baseline_median=float(np.median(baseline_for(base, cfg, run, m)[0])),
                                              compared_with=baseline_for(base, cfg, run, m)[1])
    W = cfg["quality"]["weights"]
    cat_scores = {c: float(np.mean([x["score"] for x in ms.values()])) for c, ms in cats.items()}
    wsum = sum(W[c] for c in cat_scores)
    overall = sum(W[c] * s for c, s in cat_scores.items()) / wsum if wsum else float("nan")

    od = out_dir(cfg, f"{sub}/{run}")
    em.to_csv(od / "event_metrics.csv", index=False)
    plot_timeline(run, ev, d, od / "timeline.png")
    dist_km_ = float(np.sum(ride.X[:, 6]) / cfg["signal"]["fs"] / 3600)
    harsh = {}
    if scoring != "relative":
        for m, (fine, hv) in cfg["quality"]["absolute"].items():
            harsh[m] = int(((em.metric == m) & (em.value >= hv)).sum())
    info = {m: em[em.metric == m].value for m in cfg["quality"].get("info_only", [])}
    counts = ev[ev.label != "straight"].label.value_counts().to_dict()
    dur = ride.t[-1] - ride.t[0]
    dist_km = float(np.sum(ride.X[:, 6]) / cfg["signal"]["fs"] / 3600)
    partial = len(cat_scores) < cfg["quality"].get("min_categories", 3)
    title = (f"## Overall riding quality: **{overall:.1f} / 10** (PARTIAL: only {len(cat_scores)} of "
             f"{len(W)} categories could be measured, do not compare with full scores)" if partial
             else f"## Overall riding quality: **{overall:.1f} / 10**")
    L = [f"# Ride report: {run}", "", title, "",
         f"Duration {dur / 60:.1f} min, about {dist_km:.1f} km, top speed {ride.X[:, 6].max():.0f} km/h, "
         f"video used: {'yes' if has_video else 'no'}.", ""]
    if ride.vibration:
        L += ["> Note: the IMU on this ride was shaking/clipping (loose mount), so jerk, steering-jerk, turn g-force and "
              "bump-jolt are left out. The score uses only the GPS-speed-based metrics.", ""]
    L += ["![timeline](timeline.png)", "", "## Events detected", "", "| event | count |", "|---|---|"]
    for k in ("stop", "left_turn", "right_turn", "u_turn", "speed_breaker"):
        L.append(f"| {k} | {counts.get(k, 0)} |")
    if harsh:
        tot = sum(harsh.values())
        L += ["", f"## Harsh events: {tot} ({tot / max(dist_km_, 0.1):.1f} per km)", "",
              "| type | harsh limit | count |", "|---|---|---|"]
        for m, n in harsh.items():
            L.append(f"| {METRICS[m][3]} | {cfg['quality']['absolute'][m][1]:.2f} {METRICS[m][2]} | {n} |")
    if scoring == "relative":
        expl = ("Scoring mode RELATIVE: every score is 1-10 against our 22 recorded rides: 10 = smoother than every "
                "comparable event, 5 = typical, 1 = rougher than all of them.")
    else:
        expl = ("Braking, starting and turn g-force are scored against fixed limits: 10 = at or below the 'fine' limit, "
                "1 = at or above the 'harsh' limit (config.yaml quality.absolute). Smoothness, steering jerk and "
                "speed breakers are scored against our 22 recorded rides: 10 = smoother than every comparable event, "
                "5 = typical, 1 = rougher than all of them.")
    L += ["", "## Scores per category", "",
          expl + " Jerk, steering-jerk, turn g-force and bump jolt depend on the scooter itself, so the relative "
          "ones are compared only with rides on the same scooter.", "",
          "| category | score | what was measured | this ride (median / worst) | reference |",
          "|---|---|---|---|---|"]
    for c in W:
        if c not in cats:
            L.append(f"| {c} | n/a | no such events in this ride | | |"); continue
        first = True
        for m, x in cats[c].items():
            mode = metric_mode(cfg, scoring, m)
            ref = (f"fine <= {cfg['quality']['absolute'][m][0]:.2f}, harsh >= {cfg['quality']['absolute'][m][1]:.2f} {x['unit']}"
                   if mode == "absolute" else f"typical {x['baseline_median']:.2f} {x['unit']}")
            L.append(f"| {c if first else ''} | {f'**{cat_scores[c]:.1f}**' if first else ''} | {x['name']} ({x['n']} events) | "
                     f"{x['median']:.2f} / {x['worst']:.2f} {x['unit']} | {ref} |")
            first = False
    for m, vals in info.items():
        if len(vals):
            L.append(f"| (info, not scored) | | {METRICS[m][3]} ({len(vals)} events) | {vals.median():.1f} / {vals.max():.1f} "
                     f"{METRICS[m][2]} | typical {np.median(base['metrics'][m]):.1f} {METRICS[m][2]} |")
    tips = []
    for c, sc in sorted(cat_scores.items(), key=lambda kv: kv[1]):
        if sc < cfg["quality"]["tip_below"]:
            m, x = min(cats[c].items(), key=lambda kv: kv[1]["score"])
            ref = (f"harsh limit {cfg['quality']['absolute'][m][1]:.2f} {x['unit']}" if metric_mode(cfg, scoring, m) == "absolute"
                   else f"typical {x['baseline_median']:.2f} {x['unit']}")
            tips.append(TIPS[m].format(v=f"median {x['median']:.2f} {x['unit']}, worst {x['worst']:.2f} {x['unit']}, {ref}"))
    L += ["", "## Tips", ""]
    L += [f"- {t}" for t in tips] if tips else ["- No category scored below 5."]
    if len(em):
        worst = em.dropna(subset=["score"]).sort_values("score").head(5)
        L += ["", "## Moments to look at (lowest-scoring events)", "",
              "| time in ride | video time | event | measurement | score |", "|---|---|---|---|---|"]
        for r in worst.itertuples():
            vt = f"{r.video_time_s:.1f} s" if pd.notna(r.video_time_s) else "-"
            L.append(f"| {r.start_s:.1f}-{r.end_s:.1f} s | {vt} | {r.event} | {METRICS[r.metric][3]}: "
                     f"{r.value:.2f} {METRICS[r.metric][2]} | {r.score:.1f} |")
    (od / "report.md").write_text("\n".join(L) + "\n")
    json.dump(dict(run=run, scoring=scoring, overall=overall, partial=partial, categories=cat_scores, details=cats, events=counts,
                   harsh_events=harsh, distance_km=dist_km_, tips=tips, vibration=ride.vibration),
              open(od / "report.json", "w"), indent=2)
    return overall, cat_scores, od, partial


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*", help="run folder(s) or run names")
    ap.add_argument("--model", default="event_model.pkl")
    ap.add_argument("--rebuild-baseline", action="store_true")
    ap.add_argument("--scoring", choices=["hybrid", "relative"], help="override config quality.scoring")
    ap.add_argument("--check", action="store_true", help="score all labelled rides + experienced-rider check")
    a = ap.parse_args()
    cfg = load_config()
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    if a.rebuild_baseline or not baseline_path(cfg).exists():
        print("building the quality baseline from the labelled rides (one-off, ~1 min)...")
        build_baseline(cfg, bundle)
    base = json.load(open(baseline_path(cfg)))
    if "by_vehicle" not in base:
        base = build_baseline(cfg, bundle)
    scoring = a.scoring or cfg["quality"].get("scoring", "hybrid")
    sub = "10_reports" if scoring == "hybrid" else "10_reports_relative"
    runs = labelled_runs(cfg) if a.check else a.runs
    res = {}
    for run in runs:
        run = Path(run.rstrip("/")).name
        overall, cats, od, partial = report(cfg, bundle, base, run, scoring, sub)
        res[run] = (overall, cats, partial)
        cs = ", ".join(f"{c} {s:.1f}" for c, s in cats.items())
        print(f"{run}: OVERALL {overall:.1f}/10{' (PARTIAL)' if partial else ''}  ({cs})  -> {od / 'report.md'}")
    if a.check:
        check(cfg, res, scoring, sub)


def check(cfg, res, scoring, sub):
    """Sanity check: do the riders the team called experienced come out on top?"""
    exp = cfg["quality"].get("experienced_runs", [])
    tab = pd.DataFrame([dict(run=r, overall=o, partial=p, experienced=r in exp, **{f"cat_{k}": v for k, v in c.items()})
                        for r, (o, c, p) in res.items()])
    tab = pd.concat([tab[~tab.partial].sort_values("overall", ascending=False),
                     tab[tab.partial].sort_values("overall", ascending=False)]).reset_index(drop=True)
    n_full = int((~tab.partial).sum())
    tab.insert(0, "rank", [str(i + 1) if not p else "-" for i, p in enumerate(tab.partial)])
    od = out_dir(cfg, sub)
    tab.to_csv(od / "all_rides_scores.csv", index=False)
    L = [f"# Score check ({scoring} scoring)", "",
         f"Experienced-rider rides (named by the team): {', '.join(exp)}", ""]
    for r in exp:
        if r in res:
            row = tab[tab.run == r].iloc[0]
            L.append(f"- {r}: overall {row.overall:.1f}, " + (f"rank {row['rank']}/{n_full} of the fully measured rides"
                     if not row.partial else "PARTIAL score (vibration ride, only braking/starting measurable) - not ranked"))
        else:
            L.append(f"- {r}: not in the labelled dataset, cannot be scored")
    L += ["", "```", tab.round(2).to_string(index=False), "```"]
    (od / "score_check.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:2 + len(exp) + 2]))


if __name__ == "__main__":
    main()
