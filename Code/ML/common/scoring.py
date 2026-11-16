"""Riding-quality scoring: per-event measurements -> severity -> 1-10 scores -> overall score.

Used by ride_report.py (post-ride, laptop or Pi) and live_ride.py (during collection on the Pi).
All settings are in config.yaml -> quality. The method is written up step by step in the
scoring report; in short:

  1. measure every recognised event (braking peak, sideways g, jerk, bump speed, gap to people ...)
  2. score each measurement 1-10 (absolute limits, or relative to our 22 recorded rides)
  3. give each measurement a severity: ok / harsh / critical
  4. metric score   = badness-weighted mean of its event scores (bad events count more)
     category score = mean of its metric scores
     base score     = weighted mean of the categories
  5. overall = base score - penalties for harsh and critical events, capped when critical events
     happened (one dangerous moment cannot be averaged away by smooth riding elsewhere)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from .data import _lp

# metric -> (category, lower_is_better, unit, plain name). category None = category of the event it belongs to.
METRICS = {
    "straight_jerk":   ("smoothness", True, "g/s", "jerkiness while riding straight"),
    "brake_peak_g":    ("braking", True, "g", "hardest slow-down before a stop"),
    "start_peak_g":    ("starting", True, "g", "hardest acceleration after a stop"),
    "turn_lat_g":      ("turns", True, "g", "sideways g-force in turns"),
    "turn_entry_kmh":  ("turns", True, "km/h", "speed going into turns"),
    "turn_steer_jerk": ("turns", True, "deg/s^2", "jerky steering in turns"),
    "bump_speed_kmh":  ("speed_breakers", True, "km/h", "speed over speed breakers"),
    "bump_jolt_g":     ("speed_breakers", True, "g", "vertical jolt over speed breakers"),
    "person_gap_m":    (None, False, "m", "closest person ahead while speeding up"),
    "vehicle_gap_m":   (None, False, "m", "closest vehicle ahead while speeding up"),
    "person_ttc_s":    (None, False, "s", "time to contact with a person in the path"),
    "vehicle_ttc_s":   (None, False, "s", "time to contact with a vehicle in the path"),
    # Depth-perception metrics
    "fwd_clearance":   (None, False, "depth-units", "forward clearance from depth map"),
    "road_texture":    ("environment", True, "depth-std", "road surface unevenness (depth texture)"),
}
EVENT_CATEGORY = {"straight": "smoothness", "left_turn": "turns", "right_turn": "turns", "u_turn": "turns",
                  "speed_breaker": "speed_breakers", "stop": "starting"}   # stop -> the pull-away after it
PROXIMITY = {"person_gap_m", "vehicle_gap_m", "person_ttc_s", "vehicle_ttc_s", "fwd_clearance"}
VIBRATION_UNUSABLE = {"straight_jerk", "bump_jolt_g", "turn_steer_jerk", "turn_lat_g"}
VEHICLE_DEPENDENT = {"straight_jerk", "bump_jolt_g", "turn_steer_jerk", "turn_lat_g"}
NAMES = {"straight": "straight", "stop": "stop", "left_turn": "left turn", "right_turn": "right turn",
         "u_turn": "U-turn", "speed_breaker": "speed breaker"}

TIPS = {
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
    "person_gap_m": "You sped up while people were close ahead ({v}). Ease off and give pedestrians room.",
    "vehicle_gap_m": "You sped up while close behind another vehicle ({v}). Keep a bigger gap before accelerating.",
    "person_ttc_s": "You were heading towards a person with little time to stop ({v}). Slow down early when "
                    "people are on your path.",
    "vehicle_ttc_s": "You closed in on a vehicle ahead with little time to stop ({v}). Brake earlier and keep distance.",
    "fwd_clearance": "You closed in dangerously on obstacles or surfaces ahead ({v}). "
                     "Maintain a safer forward gap.",
    "road_texture":  "The road surface texture detected by the camera showed uneven/damaged asphalt ({v}).",
}


# --------------------------------------------------------------------------- measurements
def event_metrics(ride, events, cfg, gaps: pd.DataFrame | None = None):
    """One row per (event, measurement). `gaps`: per video frame closest person/vehicle ahead (proximity.py)."""
    q = cfg["quality"]
    fs = cfg["signal"]["fs"]
    t, X = ride.t, ride.X
    v = _lp(X[:, 6], 0.5, fs) / 3.6                       # m/s, smooth
    a_long = np.gradient(v) * fs / 9.81                   # g, from GPS speed
    a_f, a_l = _lp(X[:, 0], 2.0, fs), _lp(X[:, 1], 2.0, fs)
    jerk = np.hypot(np.gradient(a_f), np.gradient(a_l)) * fs   # g/s
    yaw = _lp(X[:, 5], 1.5, fs)                           # deg/s
    lat_g = np.abs(v * np.radians(yaw)) / 9.81
    steer_jerk = np.abs(np.gradient(yaw) * fs)
    # GPS-based values are not trusted within 3 s of a GPS dropout (speed jumps when the fix comes back)
    gok = ride.info.get("gps_ok")
    if gok is not None:
        from scipy.ndimage import minimum_filter1d
        gok = minimum_filter1d(np.asarray(gok, np.uint8), size=int(6 * fs) + 1) > 0
    else:
        gok = np.ones(len(t), bool)
    rows = []
    if gaps is not None and len(gaps):
        gt = gaps.sensor_time_s.to_numpy()
        g_spd = np.interp(gt, t, X[:, 6])
        g_acc = np.interp(gt, t, a_long)
        pc = q.get("proximity", {})
        g_ok = np.interp(gt, t, gok.astype(float)) > 0.5
        moving = (g_spd >= pc.get("min_speed_kmh", 8)) & g_ok
        speeding_up = moving & (g_acc >= pc.get("min_accel_g", 0.02))
        not_braking = moving & (g_acc >= pc.get("ttc_max_decel_g", -0.03))
        # time to contact: physical limits + must stay low for 2 sampled frames in a row
        ttc = {}
        v_ms = g_spd / 3.6
        for kind, extra in (("person", pc.get("person_max_speed_ms", 2.0)), ("vehicle", 0.0)):
            if f"{kind}_ttc_s" not in gaps:
                continue
            raw = gaps[f"{kind}_ttc_s"].to_numpy(float)
            d = gaps.get(f"{kind}_path_m", gaps[f"{kind}_m"]).to_numpy(float)
            with np.errstate(divide="ignore", invalid="ignore"):
                bound = np.where(v_ms + extra > 0, d / (v_ms + extra), np.inf)
            b = np.fmax(raw, np.nan_to_num(bound, nan=np.inf))
            nxt = np.r_[b[1:], np.inf]
            ttc[kind] = np.fmax(b, np.fmin(nxt, np.r_[np.inf, b[:-1]]))   # low in this AND a neighbouring frame

    def sl(a, b):
        i, j = np.searchsorted(t, [a, b])
        return slice(max(i, 0), min(j, len(t)))

    def add(e, m, val, a=None, b=None, at=None):
        if val is not None and np.isfinite(val):
            cat = METRICS[m][0] or EVENT_CATEGORY.get(e["label"])
            rows.append(dict(event=e["label"], start_s=e["start_s"], end_s=e["end_s"],
                             video_time_s=e.get("video_time_s"), category=cat, metric=m, value=float(val),
                             at_s=float(at) if at is not None else float(e["start_s"])))

    def proximity(e, a, b):
        if gaps is None or not len(gaps):
            return
        m = (gt >= a) & (gt <= b) & speeding_up
        for col, metric in (("person_m", "person_gap_m"), ("vehicle_m", "vehicle_gap_m")):
            vals = gaps[col].to_numpy()[m]
            ok = np.isfinite(vals)
            if ok.any():
                k = np.argmin(np.where(ok, vals, np.inf))
                add(e, metric, vals[k], at=gt[m][k])
        m = (gt >= a) & (gt <= b) & not_braking
        for kind in ttc:
            vals = ttc[kind][m]
            ok = np.isfinite(vals)
            if ok.any():
                k = np.argmin(np.where(ok, vals, np.inf))
                add(e, f"{kind}_ttc_s", vals[k], at=gt[m][k])
        if "forward_clearance" in gaps:
            vals = gaps["forward_clearance"].to_numpy()[m]
            ok = np.isfinite(vals)
            if ok.any():
                k = np.argmin(np.where(ok, vals, np.inf))
                add(e, "fwd_clearance", vals[k], at=gt[m][k])

    for e in events:
        s, en = e["start_s"], e["end_s"]
        if e["label"] == "straight":
            w = sl(s, en)
            mv = X[w, 6] > q["min_moving_kmh"]
            if mv.sum() > 2 * fs:
                add(e, "straight_jerk", np.sqrt(np.mean(jerk[w][mv] ** 2)))
            proximity(e, s, en)
        elif e["label"] == "stop":
            w = sl(s - 6, s + 0.5)
            if w.stop > w.start and gok[w].all():
                k = w.start + int(np.argmin(a_long[w]))
                add(e, "brake_peak_g", max(0.0, -a_long[k]), at=t[k])
            w = sl(en - 0.5, en + 6)
            if w.stop > w.start and gok[w].all():
                k = w.start + int(np.argmax(a_long[w]))
                add(e, "start_peak_g", max(0.0, a_long[k]), at=t[k])
            proximity(e, en - 0.5, en + 6)
        elif e["label"] in ("left_turn", "right_turn", "u_turn"):
            w = sl(s, en)
            if w.stop > w.start:
                lg = np.where(gok[w], lat_g[w], -1.0)
                if lg.max() >= 0:
                    k = w.start + int(np.argmax(lg))
                    add(e, "turn_lat_g", lat_g[k], at=t[k])
                add(e, "turn_steer_jerk", np.sqrt(np.mean(steer_jerk[w] ** 2)))
                add(e, "turn_entry_kmh", X[sl(s - 1, s + 0.5), 6].mean())
            proximity(e, s, en)
        elif e["label"] == "speed_breaker":
            c = (s + en) / 2
            w = sl(c - 0.75, c + 0.75)
            if w.stop > w.start:
                if gok[w].all():
                    add(e, "bump_speed_kmh", X[w, 6].mean(), at=c)
                add(e, "bump_jolt_g", np.abs(ride.acc_up_hp[w]).max(), at=c)
            proximity(e, c - 2, c + 1)

    # --- Road surface texture context from camera depth (info-only, not scored against rider) ---
    if gaps is not None and len(gaps) and "road_texture" in gaps.columns:
        rt_vals = gaps["road_texture"].dropna().to_numpy(float)
        rt_vals = rt_vals[np.isfinite(rt_vals)]
        if len(rt_vals) >= 5:
            median_rt = float(np.median(rt_vals))
            cat = METRICS["road_texture"][0]
            rows.append(dict(event="ride", start_s=float(ride.t[0]),
                             end_s=float(ride.t[-1]), video_time_s=np.nan,
                             category=cat, metric="road_texture",
                             value=median_rt, at_s=float(ride.t[0])))

    df = pd.DataFrame(rows, columns=["event", "start_s", "end_s", "video_time_s", "category", "metric", "value", "at_s"])
    if ride.vibration and len(df):
        df = df[~df.metric.isin(VIBRATION_UNUSABLE)]
    return df.reset_index(drop=True)


# --------------------------------------------------------------------------- per-measurement scores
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
    return base["metrics"].get(m, []), "all"


def score_relative(b, m, v):
    """10 x share of baseline events that were worse; kept within 1-10."""
    b = np.asarray(b)
    if len(b) < 5:
        return np.nan
    worse = (b > v).mean() if METRICS[m][1] else (b < v).mean()
    return float(np.clip(10 * worse, 1, 10))


def score_absolute(v, fine, harsh):
    """10 at/better than `fine`, 1 at/worse than `harsh`, straight line in between (works both directions)."""
    if (v - fine) * (harsh - fine) <= 0:
        return 10.0
    if (v - harsh) * (harsh - fine) >= 0:
        return 1.0
    return float(10 - 9 * (v - fine) / (harsh - fine))


def metric_mode(cfg, scoring, m):
    q = cfg["quality"]
    if m in q.get("info_only", []):
        return "info"
    if m in PROXIMITY:
        return "absolute"
    if scoring == "relative":
        return "relative"
    if m in q["absolute"]:
        return "absolute"
    return "relative"


def severity(cfg, m, v, base_vals, mode="relative"):
    """ok / harsh / critical for one measurement (percentile rule only for relatively scored ones)."""
    q = cfg["quality"]
    lower = METRICS[m][1]
    worse = (lambda x, lim: x >= lim) if lower else (lambda x, lim: x <= lim)
    crit = q.get("critical", {}).get(m)
    if crit is not None and worse(v, crit):
        return "critical"
    if m in q["absolute"] and worse(v, q["absolute"][m][1]):
        return "harsh"
    if m in q.get("proximity", {}).get("limits", {}) and worse(v, q["proximity"]["limits"][m][1]):
        return "harsh"
    if mode == "relative" and len(base_vals) >= 20 and m not in PROXIMITY:
        p = np.percentile(base_vals, q.get("harsh_percentile", 95) if lower else 100 - q.get("harsh_percentile", 95))
        if worse(v, p):
            return "harsh"
    return "ok"


# --------------------------------------------------------------------------- whole ride
def score_ride(cfg, base, run, em, scoring="safety"):
    """em: event_metrics() output. Returns dict with the scored rows, categories, penalties and overall score."""
    q = cfg["quality"]
    agg = q.get("aggregation", {})
    em = em.copy()
    sc, sev = [], []
    for m, v in zip(em.metric, em.value):
        mode = metric_mode(cfg, "relative" if scoring == "relative" else "hybrid", m)
        b = baseline_for(base, cfg, run, m)[0]
        if mode == "absolute":
            lim = q["proximity"]["limits"][m] if m in PROXIMITY else q["absolute"][m]
            sc.append(score_absolute(v, *lim))
        elif mode == "info":
            sc.append(np.nan)
        else:
            sc.append(score_relative(b, m, v))
        sev.append("ok" if mode == "info" else severity(cfg, m, v, b, mode))
    em["score"], em["severity"] = sc, sev
    em["scoring"] = [metric_mode(cfg, "relative" if scoring == "relative" else "hybrid", m) for m in em.metric]

    def metric_score(s):
        s = np.asarray(s, float)
        s = s[np.isfinite(s)]
        if not len(s):
            return np.nan
        if scoring != "safety":
            return float(s.mean())
        w = 1 + ((10 - s) / agg.get("badness_scale", 2.0)) ** 2     # badness weight: 10 -> 1, 4 -> 10, 1 -> 21
        return float(np.sum(w * s) / np.sum(w))

    cats = {}
    for (cat, m), g in em[em.scoring != "info"].groupby(["category", "metric"]):
        if cat is None or (isinstance(cat, float) and np.isnan(cat)):
            continue
        b = baseline_for(base, cfg, run, m)
        cats.setdefault(cat, {})[m] = dict(score=metric_score(g.score), median=float(g.value.median()),
                                          worst=float(g.value.max() if METRICS[m][1] else g.value.min()),
                                          n=int(len(g)), unit=METRICS[m][2], name=METRICS[m][3],
                                          n_harsh=int((g.severity == "harsh").sum()),
                                          n_critical=int((g.severity == "critical").sum()),
                                          baseline_median=float(np.median(b[0])) if len(b[0]) else np.nan,
                                          compared_with=b[1])
    W = q["weights"]
    cat_scores = {c: float(np.nanmean([x["score"] for x in ms.values()])) for c, ms in cats.items()}
    # a category counts only if it has at least one riding measurement (gap-to-people alone is not enough;
    # its harsh / critical moments still count in the penalties below)
    cat_scores = {c: s for c, s in cat_scores.items()
                  if np.isfinite(s) and c in W and any(m not in PROXIMITY for m in cats[c])}
    wsum = sum(W[c] for c in cat_scores)
    base_score = sum(W[c] * s for c, s in cat_scores.items()) / wsum if wsum else float("nan")
    n_h, n_c = int((em.severity == "harsh").sum()), int((em.severity == "critical").sum())
    overall, penalties = base_score, []
    if scoring == "safety" and np.isfinite(base_score):
        pen = q.get("penalties", {})
        ph = min(pen.get("harsh_each", 0.25) * n_h, pen.get("harsh_max", 2.0))
        pc = pen.get("critical_each", 1.5) * n_c
        if ph:
            penalties.append(f"{n_h} harsh moment(s): -{ph:.2f}")
        if pc:
            penalties.append(f"{n_c} critical moment(s): -{pc:.2f}")
        overall = base_score - ph - pc
        for n_needed, cap in sorted(pen.get("caps", {1: 4.0, 2: 2.5}).items(), key=lambda kv: int(kv[0])):
            if n_c >= int(n_needed) and overall > cap:
                overall = cap
                penalties.append(f"capped at {cap:.1f} because of {n_c} critical moment(s)")
        overall = float(max(1.0, overall))
    partial = len(cat_scores) < q.get("min_categories", 3)
    return dict(em=em, cats=cats, cat_scores=cat_scores, base_score=base_score, overall=overall,
                penalties=penalties, n_harsh=n_h, n_critical=n_c, partial=partial, scoring=scoring)


# --------------------------------------------------------------------------- report file
def _clock(t0_utc, s, tz_hours):
    if t0_utc is None:
        return "-"
    return (t0_utc + timedelta(seconds=float(s)) + timedelta(hours=tz_hours)).strftime("%H:%M:%S")


def _mmss(s):
    s = max(0.0, float(s))
    return f"{int(s // 60):d}:{s % 60:04.1f}"


def ride_start_utc(raw):
    """UTC datetime of elapsed_s = 0 from a raw frame (utc_time column), or None."""
    try:
        r = raw.dropna(subset=["utc_time"]).iloc[0]
        t = datetime.fromisoformat(str(r["utc_time"]).replace("Z", "+00:00"))
        el = float(r["elapsed_s"]) if "elapsed_s" in r else float(r["elapsed_ns"]) / 1e9
        return t - timedelta(seconds=el)
    except Exception:
        return None


def write_report(cfg, od, run, ride, ev, res, has_video=False, t0_utc=None, notes=(), base=None, live=False):
    """report.md + report.json + event_metrics.csv into folder `od`."""
    import json
    q = cfg["quality"]
    tz = q.get("report_timezone_hours", 5.5)
    tzname = q.get("report_timezone_name", "IST")
    em, cats, cat_scores = res["em"], res["cats"], res["cat_scores"]
    W = q["weights"]
    dur = float(ride.t[-1] - ride.t[0])
    dist_km = float(np.sum(ride.X[:, 6]) / cfg["signal"]["fs"] / 3600)
    counts = ev[ev.label != "straight"].label.value_counts().to_dict() if len(ev) else {}
    overall = res["overall"]
    head = (f"## Overall riding quality: **{overall:.1f} / 10**" + (
        f" (PARTIAL: only {len(cat_scores)} of {len(W)} categories could be measured)" if res["partial"] else ""))
    L = [f"# Ride report: {run}" + (" (LIVE, ride in progress)" if live else ""), "", head, ""]
    start_clock = _clock(t0_utc, 0, tz)
    L += [f"Started {start_clock} {tzname}" + (f" on {(t0_utc + timedelta(hours=tz)).strftime('%Y-%m-%d')}" if t0_utc else "")
          + f", duration {dur / 60:.1f} min, about {dist_km:.1f} km, top speed {ride.X[:, 6].max():.0f} km/h, "
          f"video used for event recognition: {'yes' if has_video else 'no'}.", ""]
    if res["scoring"] == "safety":
        L += [f"Base score (weighted average of the categories): **{res['base_score']:.1f}**. "
              + ("Penalties: " + "; ".join(res["penalties"]) + "." if res["penalties"] else "No harsh or critical moments, no penalty."), ""]
    for n in notes:
        L += [f"> {n}", ""]
    if ride.vibration:
        L += ["> The IMU on this ride was shaking/clipping (loose mount): jerk, steering jerk, turn g-force and bump jolt "
              "are left out.", ""]
    if (od / "timeline.png").exists():
        L += ["![timeline](timeline.png)", ""]

    # critical / harsh moments first
    bad = em[em.severity.isin(["critical", "harsh"])].sort_values(["severity", "at_s"], ascending=[True, True])
    L += [f"## Critical and harsh moments: {res['n_critical']} critical, {res['n_harsh']} harsh "
          f"({(res['n_critical'] + res['n_harsh']) / max(dist_km, 0.1):.1f} per km)", ""]
    if len(bad):
        L += ["| severity | time in ride | clock time | video time | event | measurement | score |", "|---|---|---|---|---|---|---|"]
        for r in bad.itertuples():
            vt = f"{r.video_time_s + (r.at_s - r.start_s):.1f} s" if pd.notna(r.video_time_s) else "-"
            L.append(f"| **{r.severity.upper()}** | {_mmss(r.at_s)} | {_clock(t0_utc, r.at_s, tz)} | {vt} | "
                     f"{NAMES.get(r.event, r.event)} | {METRICS[r.metric][3]}: {r.value:.2f} {METRICS[r.metric][2]} | {r.score:.1f} |")
    else:
        L.append("None.")

    # every event with its time
    L += ["", "## Events detected", "", "| event | count |", "|---|---|"]
    for k in ("stop", "left_turn", "right_turn", "u_turn", "speed_breaker"):
        L.append(f"| {NAMES[k]} | {counts.get(k, 0)} |")
    L += ["", "### When each event happened", "",
          f"| # | event | start (ride time) | clock time ({tzname}) | duration | video time | measurements (score, severity) |",
          "|---|---|---|---|---|---|---|"]
    k = 0
    for e in ev[ev.label != "straight"].sort_values("start_s").itertuples():
        k += 1
        rows = em[(em.event == e.label) & (np.isclose(em.start_s, e.start_s))]
        meas = "; ".join(f"{METRICS[r.metric][3].split(' (')[0]} {r.value:.2f} {METRICS[r.metric][2]}"
                         + (f" ({r.score:.1f}" + (f", **{r.severity}**" if r.severity != "ok" else "") + ")" if pd.notna(r.score) else "")
                         for r in rows.itertuples()) or "-"
        vt = f"{e.video_time_s:.1f} s" if "video_time_s" in ev and pd.notna(getattr(e, "video_time_s", np.nan)) else "-"
        L.append(f"| {k} | {NAMES.get(e.label, e.label)} | {_mmss(e.start_s)} | {_clock(t0_utc, e.start_s, tz)} | "
                 f"{e.end_s - e.start_s:.1f} s | {vt} | {meas} |")

    # categories
    L += ["", "## Scores per category", "",
          "Each measurement is scored 1-10. Braking, starting, turn g-force, gaps to people/vehicles and forward clearance use fixed limits; "
          "smoothness, steering jerk and speed breakers are compared with our recorded rides (same scooter where it matters). "
          "Within a measurement, bad events weigh more than good ones (badness-weighted mean).", "",
          "| category | weight | score | measurement | this ride (median / worst) | reference | harsh / critical |",
          "|---|---|---|---|---|---|---|"]
    for c in W:
        if c not in cats:
            L.append(f"| {c} | {W[c]:.2f} | n/a | no such events | | | |")
            continue
        first = True
        for m, x in cats[c].items():
            if m in PROXIMITY:
                lim = q["proximity"]["limits"][m]
                ref = f"fine >= {lim[0]:.2f}, harsh <= {lim[1]:.2f} {x['unit']}" if "m" not in x["unit"] else f"fine >= {lim[0]:.1f}, harsh <= {lim[1]:.1f} m"
            elif m in q["absolute"] and res["scoring"] != "relative":
                ref = f"fine <= {q['absolute'][m][0]:.2f}, harsh >= {q['absolute'][m][1]:.2f} {x['unit']}"
            else:
                ref = f"typical {x['baseline_median']:.2f} {x['unit']}"
            L.append(f"| {c if first else ''} | {f'{W[c]:.2f}' if first else ''} | "
                     f"{f'**{cat_scores[c]:.1f}**' if first and c in cat_scores else ''} | {x['name']} ({x['n']}) | "
                     f"{x['median']:.2f} / {x['worst']:.2f} {x['unit']} | {ref} | {x['n_harsh']} / {x['n_critical']} |")
            first = False

    # Road conditions context from depth perception (informative, not penalising rider)
    env_rows = em[em.metric == "road_texture"]
    if len(env_rows):
        rt_val = float(env_rows.iloc[0]["value"])
        desc = "Smooth / flat road" if rt_val < 0.12 else ("Moderate road roughness" if rt_val < 0.25 else "Rough / uneven road")
        L += ["", "## Road Surface Conditions (Context from Depth Perception)", "",
              f"- **Measured road surface texture**: {rt_val:.3f} depth-std ({desc})",
              "- *Contextual information: Road roughness describes the road environment and does not penalise the rider's score.*"]

    tips = []
    for c, s in sorted(cat_scores.items(), key=lambda kv: kv[1]):
        if s < q["tip_below"]:
            m, x = min(cats[c].items(), key=lambda kv: kv[1]["score"])
            tips.append(TIPS[m].format(v=f"median {x['median']:.2f} {x['unit']}, worst {x['worst']:.2f} {x['unit']}"))
    for m in em[em.severity == "critical"].metric.unique():
        t = TIPS[m].format(v="critical moment, see the table above")
        if t not in tips:
            tips.insert(0, t)
    L += ["", "## Tips", ""] + ([f"- {t}" for t in tips] if tips else ["- No category scored below 5 and no critical moments."])
    L += ["", "---", "How this score is calculated: see the scoring method document. Limits and weights: config.yaml -> quality."]
    od.mkdir(parents=True, exist_ok=True)
    (od / "report.md").write_text("\n".join(L) + "\n")
    em.to_csv(od / "event_metrics.csv", index=False)
    json.dump(dict(run=run, scoring=res["scoring"], overall=overall, base_score=res["base_score"], partial=res["partial"],
                   penalties=res["penalties"], n_harsh=res["n_harsh"], n_critical=res["n_critical"],
                   categories=cat_scores, details=cats, events=counts, distance_km=dist_km, duration_s=dur,
                   start_utc=t0_utc.isoformat() if t0_utc else None, tips=tips, vibration=bool(ride.vibration), live=live),
              open(od / "report.json", "w"), indent=2, default=float)
    return od / "report.md"
