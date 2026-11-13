"""Turn one ride into model inputs (used by training AND by predict_ride / stream replay)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import Ride, load_ride, out_dir
from .features import (dino_change_features, dino_window_seq, flow_features, load_dino, load_flow,
                       sensor_features, window_centres, window_labels)


def build_ride(cfg: dict, run: str, T: int | None = None, ride: Ride | None = None, with_dino_seq: bool = True):
    w = cfg["window"]
    fs = cfg["signal"]["fs"]
    T = T or w["T"]
    ride = ride or load_ride(cfg, run)
    c = window_centres(ride, T, w["stride"])
    half = T // 2
    cg = np.r_[0, np.cumsum(ride.gap)]
    has_gap = (cg[c + half] - cg[c - half]) > 0
    labs, pur = window_labels(ride, c, T, w["bump_center_s"], fs)
    feats = sensor_features(ride, c, T, w["context_s"], fs)
    vdir = out_dir(cfg, "06_video")
    flow = load_flow(vdir, run)
    dino = load_dino(vdir, run)
    feats = pd.concat([feats, flow_features(ride, c, T, flow, fs), dino_change_features(ride, c, dino)], axis=1)
    Xw = np.stack([ride.X[i - half: i + half].T for i in c]).astype(np.float32)   # (N,7,T)
    seq, mask = dino_window_seq(ride, c, T, dino, fs) if with_dino_seq else (None, None)
    meta = pd.DataFrame({"run": run, "centre_s": ride.t[c], "t_start": ride.t[c - half],
                         "t_end": ride.t[c + half - 1], "gap": has_gap, "vibration": ride.vibration,
                         "label": labs if labs is not None else None,
                         "purity": pur if pur is not None else np.nan})
    return dict(ride=ride, meta=meta, feats=feats, Xw=Xw, dino_seq=seq, dino_mask=mask,
                has_flow=flow is not None, has_dino=dino is not None)
