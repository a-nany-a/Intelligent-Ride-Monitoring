"""Shared dataset loading, metrics and plots (Phases 5-7)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .data import load_ride, out_dir
from .events import event_scores, postprocess, true_events
from .features import CLASSES

CLASSES_NO_UTURN = [c for c in CLASSES if c != "u_turn"]


def load_dataset(cfg, T):
    d = out_dir(cfg, "04_dataset")
    z = np.load(d / f"windows_T{T}.npz", allow_pickle=True)
    meta = pd.read_csv(d / f"windows_T{T}_meta.csv")
    dino = z["dino"]
    m = z["dino_mask"]
    s = m.sum(1, keepdims=True)
    dmean = (dino.astype(np.float32) * m[..., None]).sum(1) / np.maximum(s, 1)
    dmean[s[:, 0] == 0] = np.nan
    return dict(X=z["X"], feats=z["feats"], feat_names=list(z["feat_names"]), dino=dino,
                dino_mask=m, dino_mean=dmean, meta=meta)


def class_list(no_uturn: bool):
    return CLASSES_NO_UTURN if no_uturn else CLASSES


def encode_labels(meta, feats, feat_names, no_uturn: bool):
    lab = meta["label"].astype(str).to_numpy().copy()
    if no_uturn:
        h = feats[:, feat_names.index("heading_ctx12")]
        u = lab == "u_turn"
        lab[u] = np.where(h[u] > 0, "left_turn", "right_turn")
    cls = class_list(no_uturn)
    idx = {c: i for i, c in enumerate(cls)}
    return np.array([idx.get(l, -1) for l in lab]), lab


def subset(D, mask, y):
    return dict(X=D["X"][mask], feats=D["feats"][mask], dino=D["dino"][mask], dino_mask=D["dino_mask"][mask],
                dino_mean=D["dino_mean"][mask], y=y[mask], meta=D["meta"][mask].reset_index(drop=True))


def window_metrics(y, p, classes):
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score, precision_score
    labels = list(range(len(classes)))
    present = sorted(set(y))
    return dict(accuracy=accuracy_score(y, p),
                macro_f1=f1_score(y, p, labels=present, average="macro", zero_division=0),
                recall={classes[i]: r for i, r in zip(labels, recall_score(y, p, labels=labels, average=None, zero_division=0))},
                precision={classes[i]: r for i, r in zip(labels, precision_score(y, p, labels=labels, average=None, zero_division=0))},
                f1={classes[i]: r for i, r in zip(labels, f1_score(y, p, labels=labels, average=None, zero_division=0))},
                cm=confusion_matrix(y, p, labels=labels))


_RIDES = {}


def get_ride(cfg, run):
    if run not in _RIDES:
        _RIDES[run] = load_ride(cfg, run)
    return _RIDES[run]


def postprocessed(cfg, data, proba, classes, no_uturn=False):
    """Per ride: smoothing + U-turn rule. Returns per-window post labels (int) and event stats."""
    meta = data["meta"]
    post = np.zeros(len(meta), int)
    ev_tot = {}
    idx = {c: i for i, c in enumerate(classes)}
    for run in meta["run"].unique():
        m = (meta["run"] == run).to_numpy()
        order = np.argsort(meta.loc[m, "centre_s"].to_numpy())
        cs = meta.loc[m, "centre_s"].to_numpy()[order]
        pr = proba[m][order]
        lab = np.array(classes, dtype=object)[pr.argmax(1)]
        ride = get_ride(cfg, run)
        if no_uturn:
            c2 = dict(cfg); c2["postprocess"] = dict(cfg["postprocess"], uturn_promote_deg=1e9)
            evs, pl = postprocess(ride, cs, lab, c2, pr.max(1))
        else:
            evs, pl = postprocess(ride, cs, lab, cfg, pr.max(1))
        pl = np.array([idx.get(x, idx.get("left_turn") if x == "u_turn" else 0) for x in pl])
        tmp = np.empty_like(pl); tmp[order] = pl
        post[np.flatnonzero(m)] = tmp
        tl = ride.labels.copy()
        if no_uturn:
            tl = tl.astype(object)
        te = true_events(ride.t, tl)
        if no_uturn:
            for e in te:
                if e["label"] == "u_turn":
                    e["label"] = "left_turn" if (ride.heading[np.searchsorted(ride.t, e["end_s"]) - 1] - ride.heading[np.searchsorted(ride.t, e["start_s"])]) > 0 else "right_turn"
        sc = event_scores(te, evs, cfg)
        for c, v in sc.items():
            a = ev_tot.setdefault(c, dict(n_true=0, n_pred=0, found=0, correct_pred=0))
            for k in a:
                a[k] += v[k]
    return post, ev_tot


def plot_confusion(cm, classes, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cmn = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    ax.imshow(cmn, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, f"{cm[i, j]}\n{cmn[i, j]:.0%}", ha="center", va="center", fontsize=8,
                    color="white" if cmn[i, j] > 0.6 else "black")
    ax.set_xticks(range(len(classes)), classes, rotation=35, ha="right")
    ax.set_yticks(range(len(classes)), classes)
    ax.set_xlabel("predicted"); ax.set_ylabel("true"); ax.set_title(title)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)
