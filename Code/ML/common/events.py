"""Window predictions -> events, U-turn heading check (G1), event-level scoring."""
from __future__ import annotations

import numpy as np

from .features import CLASSES


def smooth_labels(pred: np.ndarray, k: int) -> np.ndarray:
    """Majority vote over k consecutive windows. Speed-breaker windows are kept
    (they are naturally short and would be voted away)."""
    if k <= 1:
        return pred.copy()
    n = len(pred)
    out = pred.copy()
    h = k // 2
    for i in range(n):
        if pred[i] == "speed_breaker":
            continue
        seg = pred[max(0, i - h): i + h + 1]
        seg = seg[seg != "speed_breaker"]
        if len(seg):
            vals, cnt = np.unique(seg, return_counts=True)
            out[i] = vals[np.argmax(cnt)]
    return out


def to_events(centres_s: np.ndarray, labels: np.ndarray, stride_s: float, conf: np.ndarray | None = None):
    ev = []
    if len(labels) == 0:
        return ev
    s = 0
    for i in range(1, len(labels) + 1):
        if i == len(labels) or labels[i] != labels[s] or centres_s[i] - centres_s[i - 1] > 1.5 * stride_s:
            e = i - 1
            c = float(np.mean(conf[s:i])) if conf is not None else 1.0
            ev.append(dict(label=str(labels[s]), start_s=float(centres_s[s] - stride_s / 2),
                           end_s=float(centres_s[e] + stride_s / 2), confidence=c))
            s = i
    return ev


def heading_change(ride, start_s, end_s, pad_s=1.0) -> float:
    a, b = np.searchsorted(ride.t, [start_s - pad_s, end_s + pad_s])
    b = min(b, len(ride.t) - 1)
    return float(ride.heading[b] - ride.heading[a]) if b > a else 0.0


def postprocess(ride, centres_s, pred, cfg, conf=None):
    """Smoothing + merge + U-turn rule + minimum durations. Returns (events, per-window labels)."""
    ec = cfg["postprocess"]
    stride_s = cfg["window"]["stride"] / cfg["signal"]["fs"]
    lab = smooth_labels(np.asarray(pred, dtype=object), ec["smooth_windows"])
    # merge turn windows (left/right/u) into turn bouts, then decide by total heading change
    turnish = np.isin(lab, ["left_turn", "right_turn", "u_turn"])
    i = 0
    n = len(lab)
    while i < n:
        if not turnish[i]:
            i += 1; continue
        j = i
        # allow short stops (<=3 s) inside a U-turn bout
        while j + 1 < n and (turnish[j + 1] or (lab[j + 1] == "stop" and _short_run(lab, j + 1, "stop", int(3 / stride_s)))):
            j += 1
        if ride is not None:
            dh = heading_change(ride, centres_s[i], centres_s[j])
            seg = lab[i:j + 1]
            m = np.isin(seg, ["left_turn", "right_turn", "u_turn"])
            # promote only if the model itself saw a U-turn in this bout: long labelled
            # left/right turns can also exceed 140 deg (curving roads, gyro drift)
            if abs(dh) >= ec["uturn_promote_deg"] and "u_turn" in seg:
                seg[m] = "u_turn"
            elif "u_turn" in seg and abs(dh) < ec["uturn_demote_deg"]:
                seg[m & (seg == "u_turn")] = "left_turn" if dh > 0 else "right_turn"
            lab[i:j + 1] = seg
        i = j + 1
    events = to_events(centres_s, lab, stride_s, conf)
    # drop events shorter than the minimum -> relabel as neighbour (straight)
    mins = ec["min_event_s"]
    keep = []
    for e in events:
        if e["end_s"] - e["start_s"] < mins.get(e["label"], 0) and e["label"] != "straight":
            m = (centres_s >= e["start_s"]) & (centres_s <= e["end_s"])
            lab[m] = "straight"
        else:
            keep.append(e)
    events = to_events(centres_s, lab, stride_s, conf)
    return events, lab


def _short_run(lab, k, val, maxlen):
    j = k
    while j < len(lab) and lab[j] == val:
        j += 1
        if j - k > maxlen:
            return False
    return j < len(lab) and lab[j] in ("left_turn", "right_turn", "u_turn")


def true_events(t, labels, merge_uturn_gap=3.0):
    from .data import label_intervals
    ev = [dict(label=l, start_s=s, end_s=e) for l, s, e in label_intervals(t, labels)]
    out = []
    for e in ev:
        if out and e["label"] == "u_turn" and out[-1]["label"] == "u_turn" and e["start_s"] - out[-1]["end_s"] < merge_uturn_gap:
            out[-1]["end_s"] = e["end_s"]; continue
        out.append(e)
    return out


def event_scores(true_ev, pred_ev, cfg):
    """Per class: recall (found real events) and precision (predicted events that are real)."""
    ec = cfg["postprocess"]
    res = {}
    for c in CLASSES:
        if c == "straight":
            continue
        T = [e for e in true_ev if e["label"] == c]
        P = [e for e in pred_ev if e["label"] == c]
        def match(a, b):
            if c == "speed_breaker":
                ca, cb = (a["start_s"] + a["end_s"]) / 2, (b["start_s"] + b["end_s"]) / 2
                return abs(ca - cb) <= ec["bump_tolerance_s"] + (a["end_s"] - a["start_s"]) / 2
            ov = min(a["end_s"], b["end_s"]) - max(a["start_s"], b["start_s"])
            return ov > ec["match_overlap"] * min(a["end_s"] - a["start_s"], b["end_s"] - b["start_s"])
        tp_t = sum(any(match(t, p) for p in P) for t in T)
        tp_p = sum(any(match(p, t) for t in T) for p in P)
        res[c] = dict(n_true=len(T), n_pred=len(P), found=tp_t, correct_pred=tp_p)
    return res
