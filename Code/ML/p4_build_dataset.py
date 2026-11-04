"""Phase 4 - cut all labelled rides into windows and save one dataset file per window length.

Output: ml_outputs/04_dataset/windows_T<T>.npz  +  windows_T<T>_meta.csv
  X        (N,7,T)  bike-frame IMU + speed (for the Transformer)
  feats    (N,F)    hand-made sensor + video features (for LightGBM)
  dino     (N,8,384) float16 frame embeddings inside each window, dino_mask (N,8)
  meta: run, split, centre_s, t_start, t_end, label, purity, gap, vibration, train_ok
"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import labelled_runs, load_config, out_dir, split_of  # noqa: E402
from common.dataset import build_ride  # noqa: E402


def _one(args):
    cfg, run, T = args
    d = build_ride(cfg, run, T)
    d["meta"]["split"] = split_of(cfg, run)
    d.pop("ride")
    return run, d


def build(cfg, T):
    runs = labelled_runs(cfg)
    parts = {}
    with ProcessPoolExecutor(6) as ex:
        for run, d in ex.map(_one, [(cfg, r, T) for r in runs]):
            parts[run] = d
            m = d["meta"]
            print(f"  {run:22s} {m.split.iloc[0]:5s} windows={len(m):5d} vib={bool(m.vibration.iloc[0])!s:5s} "
                  f"flow={d['has_flow']!s:5s} dino={d['has_dino']!s:5s}", flush=True)
    meta = pd.concat([parts[r]["meta"] for r in runs], ignore_index=True)
    feats = pd.concat([parts[r]["feats"] for r in runs], ignore_index=True)
    X = np.concatenate([parts[r]["Xw"] for r in runs])
    dino = np.concatenate([parts[r]["dino_seq"] for r in runs]).astype(np.float16)
    dmask = np.concatenate([parts[r]["dino_mask"] for r in runs])

    ok = ~meta.gap & ((meta.purity >= cfg["window"]["min_purity"]) | (meta.label == "speed_breaker"))
    # P9 / G10: vibration rides never contribute speed-breaker windows (accel is clipped there)
    ok &= ~(meta.vibration & (meta.label == "speed_breaker"))
    meta["train_ok"] = ok
    meta["eval_ok"] = ~meta.gap & ~(meta.vibration & (meta.label == "speed_breaker"))

    d = out_dir(cfg, "04_dataset")
    np.savez_compressed(d / f"windows_T{T}.npz", X=X, feats=feats.to_numpy(np.float32),
                        feat_names=np.array(feats.columns), dino=dino, dino_mask=dmask)
    meta.to_csv(d / f"windows_T{T}_meta.csv", index=False)
    print(f"\nT={T}: {len(meta)} windows, {int(ok.sum())} usable for training")
    tab = meta[meta.train_ok].groupby(["split", "label"]).size().unstack(0).fillna(0).astype(int)
    print(tab)
    for s in ("val", "test"):
        for c, v in tab[s].items() if s in tab else []:
            if v < 30:
                print(f"  WARNING: only {v} {c} windows in {s} (expected for rare classes)")
    tab.to_csv(d / f"class_counts_T{T}.csv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--T", type=int, nargs="*")
    a = ap.parse_args()
    cfg = load_config()
    for T in a.T or [cfg["window"]["T"]]:
        build(cfg, T)


if __name__ == "__main__":
    main()
