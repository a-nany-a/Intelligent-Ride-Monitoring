"""Window cutting + hand-made features (sensor + video).

Every window is centred at sample c; it covers [c - T/2, c + T/2).
Context features (heading change over 3/6/12 s etc.) are centred on the same point,
so a live system reports an event ~context/2 seconds late - fine for this project.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .data import Ride

CLASSES = ["straight", "stop", "left_turn", "right_turn", "u_turn", "speed_breaker"]


def window_centres(ride: Ride, T: int, stride: int) -> np.ndarray:
    n = len(ride.t)
    return np.arange(T // 2, n - T // 2, stride)


def window_labels(ride: Ride, centres: np.ndarray, T: int, bump_center_s: float, fs: float):
    """Return (label str array, purity) for each window."""
    if ride.labels is None:
        return None, None
    L = ride.labels
    is_bump = (L == "speed_breaker").astype(np.int32)
    cb = np.r_[0, np.cumsum(is_bump)]
    hb = int(round(bump_center_s * fs))
    labs, pur = [], []
    for c in centres:
        lo, hi = max(c - hb, 0), min(c + hb + 1, len(L))
        if cb[hi] - cb[lo] > 0:
            labs.append("speed_breaker"); pur.append(1.0); continue
        w = L[c - T // 2: c + T // 2]
        lab = L[c]
        labs.append(lab); pur.append(float(np.mean(w == lab)))
    return np.asarray(labs), np.asarray(pur)


def _stats(prefix: str, x: np.ndarray) -> dict:
    return {f"{prefix}_mean": x.mean(), f"{prefix}_std": x.std(), f"{prefix}_min": x.min(),
            f"{prefix}_max": x.max(), f"{prefix}_p2p": x.max() - x.min()}


def sensor_features(ride: Ride, centres: np.ndarray, T: int, context_s: list[float], fs: float) -> pd.DataFrame:
    X, H = ride.X, ride.heading
    n = len(ride.t)
    rows = []
    half = T // 2
    for c in centres:
        w = X[c - half: c + half]
        f = {}
        for j, name in enumerate(Ride.CHANNELS):
            f.update(_stats(name, w[:, j]))
        f["a_hmag_std"] = np.linalg.norm(w[:, :2], axis=1).std()
        f["jerk_up_std"] = np.diff(w[:, 2]).std() * fs
        f["jerk_fwd_std"] = np.diff(w[:, 0]).std() * fs
        hp = ride.acc_up_hp[c - half: c + half]
        f["acc_up_hp_absmax"] = np.abs(hp).max()
        f["acc_up_hp_std"] = hp.std()
        # bump shape: energy of the central 0.8 s vs the whole window
        k = int(0.4 * fs)
        cen = hp[half - k: half + k]
        f["acc_up_hp_center_ratio"] = (cen ** 2).mean() / ((hp ** 2).mean() + 1e-9)
        ph = ride.pitch_hp[c - half: c + half]
        f["pitch_hp_p2p"] = ph.max() - ph.min()
        f["pitch_hp_std"] = ph.std()
        f["gyro_mag_mean"] = np.linalg.norm(w[:, 3:6], axis=1).mean()
        f["heading_win"] = H[c + half - 1] - H[c - half]
        for cs in context_s:
            k = int(cs * fs / 2)
            lo, hi = max(c - k, 0), min(c + k, n - 1)
            f[f"heading_ctx{cs:g}"] = H[hi] - H[lo]
            f[f"speed_ctx{cs:g}_min"] = X[lo:hi, 6].min()
            f[f"speed_ctx{cs:g}_mean"] = X[lo:hi, 6].mean()
            f[f"yawabs_ctx{cs:g}"] = np.abs(X[lo:hi, 5]).mean()
        # heading change of the whole "turning bout" around the centre (for u-turn)
        f["heading_ctx_absmax"] = max(abs(f[f"heading_ctx{cs:g}"]) for cs in context_s)
        rows.append(f)
    return pd.DataFrame(rows).astype(np.float32)


# --------------------------------------------------------------------------- video
def load_flow(vdir: Path, run: str) -> pd.DataFrame | None:
    f = vdir / f"{run}_flow.csv"
    if not f.exists():
        return None
    df = pd.read_csv(f)
    return df if len(df) > 20 else None


def load_dino(vdir: Path, run: str):
    f = vdir / f"{run}_dino.npz"
    if not f.exists():
        return None
    z = np.load(f)
    return (z["t"], z["emb"].astype(np.float32)) if len(z["t"]) > 10 else None


FLOW_COLS = ["vid_yaw_mean", "vid_yaw_absmax", "vid_pitch_p2p", "vid_pitch_std", "vid_dy_absmax",
             "vid_bg_mag", "vid_road_mag", "vid_stationary_frac",
             "vid_heading_ctx3", "vid_heading_ctx6", "vid_heading_ctx12", "vid_pitch_p2p_rel", "vid_ok"]


def flow_features(ride: Ride, centres: np.ndarray, T: int, flow: pd.DataFrame | None, fs: float) -> pd.DataFrame:
    n = len(centres)
    if flow is None:
        out = pd.DataFrame(np.nan, index=range(n), columns=FLOW_COLS, dtype=np.float32)
        out["vid_ok"] = 0.0
        return out
    ft = flow["timestamp"].to_numpy()
    yaw = flow["yaw_rate_dps"].to_numpy()
    pitch = flow["pitch_rate_dps"].to_numpy()
    dy = flow["dy_bg"].to_numpy()
    bg = flow["bg_mag"].to_numpy()
    road = flow["road_mag"].to_numpy()
    stat = flow["is_stationary"].astype(float).to_numpy()
    yd = flow["yaw_delta_deg"].to_numpy()
    cyd = np.r_[0, np.cumsum(yd)]
    # ride-level robust pitch scale (adapts to road roughness / camera shake)
    pitch_scale = np.median(np.abs(pitch - np.median(pitch))) + 1e-6
    half = T / 2 / fs
    rows = []
    for c in centres:
        tc = ride.t[c]
        a, b = np.searchsorted(ft, [tc - half, tc + half])
        if b - a < 3:
            rows.append({k: np.nan for k in FLOW_COLS} | {"vid_ok": 0.0}); continue
        p = pitch[a:b]
        r = {"vid_yaw_mean": yaw[a:b].mean(), "vid_yaw_absmax": np.abs(yaw[a:b]).max(),
             "vid_pitch_p2p": p.max() - p.min(), "vid_pitch_std": p.std(),
             "vid_dy_absmax": np.abs(dy[a:b]).max(), "vid_bg_mag": bg[a:b].mean(),
             "vid_road_mag": road[a:b].mean(), "vid_stationary_frac": stat[a:b].mean(),
             "vid_pitch_p2p_rel": (p.max() - p.min()) / pitch_scale, "vid_ok": 1.0}
        for cs in (3, 6, 12):
            a2, b2 = np.searchsorted(ft, [tc - cs / 2, tc + cs / 2])
            r[f"vid_heading_ctx{cs}"] = cyd[b2] - cyd[a2]
        rows.append(r)
    return pd.DataFrame(rows, columns=FLOW_COLS).astype(np.float32)


def dino_window_seq(ride: Ride, centres: np.ndarray, T: int, dino, fs: float, K: int = 8):
    """(N,K,384) frame embeddings inside each window + (N,K) mask; nearest-frame fill."""
    n = len(centres)
    seq = np.zeros((n, K, 384), np.float32)
    mask = np.zeros((n, K), np.float32)
    if dino is None:
        return seq, mask
    dt, de = dino
    half = T / 2 / fs
    for i, c in enumerate(centres):
        tc = ride.t[c]
        targets = np.linspace(tc - half, tc + half, K)
        j = np.clip(np.searchsorted(dt, targets), 1, len(dt) - 1)
        j = np.where(np.abs(dt[j - 1] - targets) < np.abs(dt[j] - targets), j - 1, j)
        ok = np.abs(dt[j] - targets) < 0.5
        seq[i] = de[j]
        mask[i] = ok
    return seq, mask


def dino_change_features(ride: Ride, centres: np.ndarray, dino) -> pd.DataFrame:
    """Scene-change speed: cosine distance between frames +-1.5 s and +-3 s around centre."""
    n = len(centres)
    cols = ["dino_change3", "dino_change6"]
    if dino is None:
        return pd.DataFrame(np.nan, index=range(n), columns=cols, dtype=np.float32)
    dt, de = dino
    den = de / (np.linalg.norm(de, axis=1, keepdims=True) + 1e-6)
    out = np.full((n, 2), np.nan, np.float32)
    for i, c in enumerate(centres):
        tc = ride.t[c]
        for k, h in enumerate((1.5, 3.0)):
            a, b = np.searchsorted(dt, [tc - h, tc + h])
            b = min(b, len(dt) - 1)
            if a < len(dt) and b > a and abs(dt[a] - (tc - h)) < 0.5 and abs(dt[b] - (tc + h)) < 0.5:
                out[i, k] = 1 - float(den[a] @ den[b])
    return pd.DataFrame(out, columns=cols)
