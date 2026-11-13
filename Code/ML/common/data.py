"""Shared loading / resampling / bike-frame rotation.

Nothing in runs/ is ever written to.  Everything derived is returned in memory
or cached under ml_outputs/derived/.
"""
from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.signal import butter, sosfiltfilt

REPO = Path(__file__).resolve().parents[3]
ML_DIR = REPO / "Code" / "ML"


# --------------------------------------------------------------------------- config
def load_config(path: str | os.PathLike | None = None) -> dict:
    path = Path(path) if path else ML_DIR / "config.yaml"
    with open(path) as f:
        cfg = yaml.safe_load(f)
    p = cfg["paths"]
    for k in ("runs_csv", "outputs", "models", "teammate_code"):
        p[k] = str((REPO / p[k]).resolve()) if not os.path.isabs(p[k]) else p[k]
    # where the camera.h264 / camera.pts folders live: differs per laptop, so it can be set without
    # editing this file:  export ESW_RUNS_VIDEO=/path/to/runs
    p["runs_video"] = os.path.expanduser(os.environ.get("ESW_RUNS_VIDEO", p["runs_video"]))
    dm = cfg["video"]["dino_model"]
    if (REPO / dm).exists():
        cfg["video"]["dino_model"] = str(REPO / dm)
    elif dm.startswith("Code/"):
        cfg["video"]["dino_model"] = "facebook/dinov2-small"   # fall back to Hugging Face download
    return cfg


def out_dir(cfg: dict, sub: str) -> Path:
    d = Path(cfg["paths"]["outputs"]) / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


def labelled_runs(cfg: dict) -> list[str]:
    return sorted(Path(f).parent.name for f in glob.glob(f"{cfg['paths']['runs_csv']}/*/imu_gps_labelled.csv"))


def split_of(cfg: dict, run: str) -> str:
    if run in cfg["split"]["test"]:
        return "test"
    if run in cfg["split"]["val"]:
        return "val"
    return "train"


def video_dir(cfg: dict, run: str) -> Path:
    name = cfg.get("video_folder_alias", {}).get(run, run)
    return Path(cfg["paths"]["runs_video"]) / name


def find_video(cfg: dict, run: str) -> tuple[Path | None, Path | None]:
    d = video_dir(cfg, run)
    vids = sorted(d.glob("*.h264"))
    pts = d / "camera.pts"
    return (vids[0] if vids else None), (pts if pts.exists() else None)


def read_pts(pts_path: Path) -> np.ndarray:
    """camera.pts (timecode v2) -> seconds relative to first frame."""
    vals = [float(x) for x in open(pts_path).read().split("\n")[1:] if x.strip()]
    return np.asarray(vals) / 1000.0


# --------------------------------------------------------------------------- raw load
def _raw_frame(cfg: dict, run: str) -> tuple[pd.DataFrame, bool]:
    """Return per-IMU-sample frame with elapsed_s, ax..gz, speed, label (if any)."""
    lab = Path(cfg["paths"]["runs_csv"]) / run / "imu_gps_labelled.csv"
    if lab.exists():
        df = pd.read_csv(lab, low_memory=False)
        return df, True
    for base in (Path(cfg["paths"]["runs_csv"]) / run, video_dir(cfg, run)):
        f = base / "imu.csv"
        if f.exists():
            df = pd.read_csv(f, low_memory=False)
            df["elapsed_s"] = df["elapsed_ns"] / 1e9
            if "gps_status" in df:
                df["gps_valid"] = (df["gps_status"] == "VALID").astype(int)
            df["labels"] = None
            return df, False
    raise FileNotFoundError(f"no imu data for {run}")


def video_offset_s(cfg: dict, run: str, raw: pd.DataFrame | None = None) -> float | None:
    """sensor elapsed_s = camera_video_time_s + offset."""
    if raw is not None and "camera_video_time_s" in raw:
        m = raw["camera_video_time_s"].notna() & (raw.get("camera_frame_idx", 0) != -1)
        if m.sum() > 10:
            return float(np.median(raw.loc[m, "elapsed_s"] - raw.loc[m, "camera_video_time_s"]))
    for base in (Path(cfg["paths"]["runs_csv"]) / run, video_dir(cfg, run)):
        f = base / "synchronized_dataset_v2.csv"
        if f.exists():
            s = pd.read_csv(f, usecols=["video_time_s", "elapsed_s"], nrows=2000)
            return float(np.median(s["elapsed_s"] - s["video_time_s"]))
    return None


# --------------------------------------------------------------------------- signal
def _lp(x: np.ndarray, fc: float, fs: float, order: int = 4) -> np.ndarray:
    sos = butter(order, fc / (fs / 2), output="sos")
    return sosfiltfilt(sos, x, axis=0)


@dataclass
class Ride:
    run: str
    t: np.ndarray                 # (N,) seconds, uniform fs grid
    X: np.ndarray                 # (N,7) a_fwd a_lat a_up g_roll g_pitch g_yaw speed
    gap: np.ndarray               # (N,) bool  - grid point far from any real sample
    labels: np.ndarray | None     # (N,) str or None
    heading: np.ndarray           # (N,) integrated yaw, degrees (+ = left)
    acc_up_hp: np.ndarray         # (N,) vertical accel minus slow trend (g) - bump signal
    pitch_hp: np.ndarray          # (N,) pitch rate minus slow trend
    vibration: bool
    video_offset: float | None
    info: dict = field(default_factory=dict)

    CHANNELS = ["a_fwd", "a_lat", "a_up", "g_roll", "g_pitch", "g_yaw", "speed"]


def load_ride(cfg: dict, run: str) -> Ride:
    raw, has_labels = _raw_frame(cfg, run)
    raw = raw.sort_values("elapsed_s").drop_duplicates("elapsed_s")
    if "imu_read_ok" in raw:
        raw = raw[raw["imu_read_ok"] == 1]
    ts = raw["elapsed_s"].to_numpy(float)
    acc = raw[["ax_g", "ay_g", "az_g"]].to_numpy(float)
    gyr = raw[["gx_deg_s", "gy_deg_s", "gz_deg_s"]].to_numpy(float)
    spd_raw = pd.to_numeric(raw["gps_speed_kmh"], errors="coerce")
    gps_ok = spd_raw.notna().to_numpy().copy()
    if "gps_valid" in raw:
        gps_ok &= (pd.to_numeric(raw["gps_valid"], errors="coerce") == 1).to_numpy()
    spd = spd_raw.ffill().fillna(0).to_numpy(float)
    lab = raw["labels"].astype(str).to_numpy() if has_labels else None
    return ride_from_arrays(cfg, run, ts, acc, gyr, spd, lab, video_offset=video_offset_s(cfg, run, raw), gps_ok=gps_ok)


def estimate_orientation(cfg, t, acc_g, gyr_g, spd_g):
    """Gravity 'up', forward axis (from GPS acceleration) and gyro bias."""
    sig = cfg["signal"]
    fs = sig["fs"]
    gmag = np.linalg.norm(gyr_g, axis=1)
    still = (spd_g < sig["stationary_speed_kmh"]) & (_lp(gmag, 1.0, fs) < 4.0)
    if still.sum() < 2 * fs:
        still = spd_g < np.percentile(spd_g, 10) + 0.5
    acc_slow = _lp(acc_g, 0.3, fs)
    up = np.median(acc_slow[still], axis=0)
    up /= np.linalg.norm(up)
    gyro_bias = np.median(gyr_g[still], axis=0) if still.sum() > fs else np.zeros(3)
    ref = np.eye(3)[np.argmin(np.abs(up))]
    e1 = ref - ref.dot(up) * up
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up, e1)
    a_h = _lp(acc_g, 0.5, fs)
    h1, h2 = a_h @ e1, a_h @ e2
    dv = np.gradient(_lp(spd_g, 0.5, fs)) * fs / 3.6 / 9.81      # g
    mv = spd_g > 5
    best_th, best_c = 0.0, -2.0
    if mv.sum() > 10 * fs:
        for th in np.radians(np.arange(0, 360, 2)):
            proj = np.cos(th) * h1[mv] + np.sin(th) * h2[mv]
            c = np.corrcoef(proj, dv[mv])[0, 1]
            if c > best_c:
                best_c, best_th = c, th
    fwd = np.cos(best_th) * e1 + np.sin(best_th) * e2
    return dict(up=up, fwd=fwd, gyro_bias=gyro_bias, fwd_corr=float(best_c))


def ride_from_arrays(cfg, run, ts, acc, gyr, spd, lab=None, video_offset=None, orientation=None, vibration=None,
                     gps_ok=None) -> Ride:
    sig = cfg["signal"]
    fs = sig["fs"]
    t = np.arange(max(ts[0], 0.0), ts[-1], 1.0 / fs)
    idx = np.clip(np.searchsorted(ts, t), 1, len(ts) - 1)
    # a grid point is a "gap" if the surrounding real samples are > max_gap apart
    gap = (ts[idx] - ts[idx - 1]) > sig["max_gap_s"]
    acc_g = np.stack([np.interp(t, ts, acc[:, i]) for i in range(3)], 1)
    gyr_g = np.stack([np.interp(t, ts, gyr[:, i]) for i in range(3)], 1)
    spd_g = np.interp(t, ts, spd)
    # GPS is 1 Hz sample-and-hold -> smooth to a ramp
    k = int(fs)
    spd_g = np.convolve(np.pad(spd_g, (k // 2, k - k // 2 - 1), mode="edge"), np.ones(k) / k, mode="valid")
    labels = None
    if lab is not None:
        j = np.searchsorted(ts, t).clip(0, len(ts) - 1)
        labels = lab[j]

    # vibration (P9): median |acc| while moving
    acc_mag = np.linalg.norm(acc_g, axis=1)
    moving = spd_g > 8
    med_moving = float(np.median(acc_mag[moving])) if moving.sum() > fs else 1.0
    vib = vibration if vibration is not None else (run in cfg.get("vibration_runs", []) or med_moving > sig["vibration_auto_g"])
    fa = sig["lp_acc_hz_vibration"] if vib else sig["lp_acc_hz"]
    fg = sig["lp_gyro_hz_vibration"] if vib else sig["lp_gyro_hz"]
    acc_f = _lp(acc_g, fa, fs)
    gyr_f = _lp(gyr_g, fg, fs)

    o = orientation or estimate_orientation(cfg, t, acc_g, gyr_g, spd_g)
    up, fwd, gyro_bias = o["up"], o["fwd"], o["gyro_bias"]
    lat = np.cross(up, fwd)           # + = left

    a_up = acc_f @ up
    a_fwd = acc_f @ fwd
    a_lat = acc_f @ lat
    gb = gyr_f - gyro_bias
    g_yaw = gb @ up                    # + = turning left (counter-clockwise from above)
    g_roll = gb @ fwd
    g_pitch = gb @ lat

    yaw_slow = _lp(gyr_g - gyro_bias, 2.0, fs) @ up
    heading = np.cumsum(yaw_slow) / fs

    acc_up_raw = (acc_g @ up) if not vib else a_up
    acc_up_hp = acc_up_raw - _lp(acc_up_raw, 0.5, fs)
    pitch_raw = ((gyr_g - gyro_bias) @ lat) if not vib else g_pitch
    pitch_hp = pitch_raw - _lp(pitch_raw, 0.5, fs)

    X = np.stack([a_fwd, a_lat, a_up, g_roll, g_pitch, g_yaw, spd_g], 1).astype(np.float32)
    return Ride(run=run, t=t, X=X, gap=gap, labels=labels, heading=heading,
                acc_up_hp=acc_up_hp, pitch_hp=pitch_hp, vibration=bool(vib),
                video_offset=video_offset,
                info=dict(fwd_corr=o["fwd_corr"], med_acc_moving_g=med_moving, orientation=o,
                          n_raw=len(ts), has_labels=lab is not None,
                          gps_ok=(np.interp(t, ts, np.asarray(gps_ok, float)) > 0.5) if gps_ok is not None else None,
                          duration_s=float(t[-1] - t[0]) if len(t) else 0.0))


def label_intervals(t: np.ndarray, labels: np.ndarray) -> list[tuple[str, float, float]]:
    """Per-sample labels -> [(label, start_s, end_s)]."""
    out = []
    if labels is None or len(labels) == 0:
        return out
    change = np.flatnonzero(labels[1:] != labels[:-1]) + 1
    starts = np.r_[0, change]
    ends = np.r_[change, len(labels)]
    for s, e in zip(starts, ends):
        out.append((str(labels[s]), float(t[s]), float(t[e - 1])))
    return out
