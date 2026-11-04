"""Phases 5 + 6 - train and compare models on the VALIDATION rides and with grouped
cross-validation (test rides are never touched here).

Compared (G5, G7, G9):
  lgbm  sensor          LightGBM, IMU+GPS only                      (reference)
  lgbm  sensor+flow     + teammate's optical-flow video features    (Pi-friendly)
  lgbm  sensor+video    + optical flow + DINOv2 features
  tst   sensor          paper2 Transformer, IMU+GPS only
  tst   sensor+video    Transformer + optical flow + DINOv2 GRU (fusion, video dropout)
  lgbm  video           video only (to show how much the camera alone knows)

Selection rule (G8 + G9): the final model must use video -> best CV macro-F1 among
models that include video.  The sensor-only numbers are reported next to it.
U-turn check (G1): the chosen config is retrained with u_turn merged into
left/right; if accuracy improves by more than the fold spread we recommend removing it.

Outputs: ml_outputs/05_models/*  and  Code/ML/models/event_model.pkl
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import load_config, out_dir  # noqa: E402
from common.evaluate import (class_list, encode_labels, load_dataset, plot_confusion, postprocessed,  # noqa: E402
                             subset, window_metrics)
from common.models import make_model  # noqa: E402

EXPERIMENTS = [("lgbm", "sensor"), ("lgbm", "sensor+flow"), ("lgbm", "sensor+video"), ("lgbm", "video"),
               ("tst", "sensor"), ("tst", "sensor+video")]


def masks(D, y, split):
    m = D["meta"]
    tr = (m.split == split).to_numpy() if isinstance(split, str) else m.run.isin(split).to_numpy()
    return tr


def fit_eval(cfg, D, y, kind, fset, train_runs, eval_runs, val_runs, classes, no_uturn, fixed=None):
    meta = D["meta"]
    trm = meta.run.isin(train_runs).to_numpy() & meta.train_ok.to_numpy() & (y >= 0)
    vam = meta.run.isin(val_runs).to_numpy() & meta.train_ok.to_numpy() & (y >= 0) if val_runs else None
    evm = meta.run.isin(eval_runs).to_numpy() & meta.eval_ok.to_numpy() & (y >= 0)
    model = make_model(kind, cfg, fset, len(classes))
    if fixed is not None:            # CV: no early-stopping set, use fixed size from the main run
        if kind == "lgbm":
            model.cfg = dict(cfg); model.cfg["lightgbm"] = dict(cfg["lightgbm"], n_estimators=fixed)
        else:
            model.cfg = dict(cfg); model.cfg["tst"] = dict(cfg["tst"], epochs=fixed)
    t0 = time.time()
    model.fit(subset(D, trm, y), subset(D, vam, y) if vam is not None and fixed is None else None, D["feat_names"])
    ev = subset(D, evm, y)
    P = model.predict_proba(ev)
    p = P.argmax(1)
    wm = window_metrics(ev["y"], p, classes)
    post, evstats = postprocessed(cfg, ev, P, classes, no_uturn)
    pm = window_metrics(ev["y"], post, classes)
    size = (model.m.best_iteration_ or cfg["lightgbm"]["n_estimators"]) if kind == "lgbm" else \
        (int(np.argmin([h.get("val_loss", 1e9) for h in model.history])) + 1 if model.history and "val_loss" in model.history[0] else cfg["tst"]["epochs"])
    return model, dict(raw=wm, post=pm, events=evstats, secs=time.time() - t0, size=size, y=ev["y"], p=p, post_p=post, P=P,
                       meta=ev["meta"])


def summarise(name, r, classes):
    w, p = r["raw"], r["post"]
    s = dict(model=name, acc_raw=w["accuracy"], f1_raw=w["macro_f1"], acc=p["accuracy"], macro_f1=p["macro_f1"])
    for c in classes:
        s[f"recall_{c}"] = p["recall"][c]
    for c, v in r["events"].items():
        s[f"ev_found_{c}"] = f"{v['found']}/{v['n_true']}"
    return s


def cv_folds(cfg, runs_all):
    vib = set(cfg["vibration_runs"])
    clean = [r for r in runs_all if r not in vib]
    rng = np.random.RandomState(0)
    clean = list(rng.permutation(clean))
    k = 4
    return [clean[i::k] for i in range(k)], [r for r in runs_all if r in vib]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--T", type=int, default=None)
    ap.add_argument("--only", nargs="*", help="e.g. lgbm:sensor+flow")
    ap.add_argument("--no-cv", action="store_true")
    ap.add_argument("--cv-kinds", nargs="*", default=["lgbm"],
                    help="model kinds that get 4-fold CV (the Transformer is ~10 min per fit on CPU, so only val by default)")
    ap.add_argument("--save", nargs="*", help="only save these, e.g. lgbm:video=video_model.pkl (skips the default saves)")
    ap.add_argument("--window-search", action="store_true", help="compare T=104/156/208 with the best LightGBM video model")
    a = ap.parse_args()
    cfg = load_config()
    T = a.T or cfg["window"]["T"]
    od = out_dir(cfg, "05_models")
    md = Path(cfg["paths"]["models"]); md.mkdir(parents=True, exist_ok=True)

    D = load_dataset(cfg, T)
    meta = D["meta"]
    train_runs = sorted(meta[meta.split == "train"].run.unique())
    val_runs = sorted(meta[meta.split == "val"].run.unique())
    print(f"T={T}  train rides={len(train_runs)}  val rides={len(val_runs)}  (test rides untouched)\n")

    exps = EXPERIMENTS
    if a.only:
        exps = [tuple(x.split(":")) for x in a.only]

    rows, results = [], {}
    for no_uturn in (False,):
        classes = class_list(no_uturn)
        y, _ = encode_labels(meta, D["feats"], D["feat_names"], no_uturn)
        for kind, fset in exps:
            name = f"{kind}:{fset}"
            model, r = fit_eval(cfg, D, y, kind, fset, train_runs, val_runs, val_runs, classes, no_uturn)
            results[name] = (model, r)
            s = summarise(name, r, classes)
            s["split"] = "val"
            print(f"[val] {name:18s} acc={s['acc']:.3f} macroF1={s['macro_f1']:.3f} (raw acc {s['acc_raw']:.3f})  "
                  f"{r['secs']:.0f}s", flush=True)
            if not a.no_cv and kind in a.cv_kinds:
                folds, vib = cv_folds(cfg, train_runs + val_runs)
                accs, f1s = [], []
                for fi, held in enumerate(folds):
                    tr = [x for x in train_runs + val_runs if x not in held]
                    _, rc = fit_eval(cfg, D, y, kind, fset, tr, held, None, classes, no_uturn, fixed=r["size"])
                    accs.append(rc["post"]["accuracy"]); f1s.append(rc["post"]["macro_f1"])
                s.update(cv_acc_mean=np.mean(accs), cv_acc_std=np.std(accs), cv_f1_mean=np.mean(f1s), cv_f1_std=np.std(f1s))
                print(f"      CV(4 folds by ride): acc {np.mean(accs):.3f}±{np.std(accs):.3f}  "
                      f"macroF1 {np.mean(f1s):.3f}±{np.std(f1s):.3f}", flush=True)
            rows.append(s)
            plot_confusion(r["post"]["cm"], classes, od / f"cm_val_{kind}_{fset.replace('+', '_')}.png", f"VAL {name}")
            if kind == "tst":
                pd.DataFrame(model.history).to_csv(od / f"curve_{kind}_{fset.replace('+', '_')}.csv", index=False)
                _plot_curve(model.history, od / f"curve_{kind}_{fset.replace('+', '_')}.png", name)

    tab = pd.DataFrame(rows)
    key = "cv_f1_mean" if "cv_f1_mean" in tab else "macro_f1"
    video_models = tab[~tab.model.str.endswith(":sensor")]
    best = video_models.sort_values(key, ascending=False, na_position="last").iloc[0]["model"]
    if key == "cv_f1_mean":
        bv = tab.loc[tab.model == best, "macro_f1"].iloc[0]
        for _, r in video_models[video_models[key].isna()].iterrows():
            if r["macro_f1"] > bv + 0.03:
                print(f"NOTE: {r['model']} (val only, no CV) beats {best} on val macro-F1 "
                      f"{r['macro_f1']:.3f} vs {bv:.3f} -> selecting it")
                best = r["model"]; bv = r["macro_f1"]
    sensor_best = tab[tab.model.str.endswith(":sensor")].sort_values(key, ascending=False, na_position="last")
    print("\n" + tab.drop(columns=[c for c in tab if c.startswith("ev_")]).round(3).to_string(index=False))
    print(f"\nSelected (best {key} among models that use video): {best}")
    if len(sensor_best):
        print(f"Best sensor-only for comparison: {sensor_best.iloc[0]['model']} ({key}={sensor_best.iloc[0][key]:.3f})")

    # ---- U-turn ablation (G1)
    kind, fset = best.split(":")
    abl = best if kind in a.cv_kinds else video_models[video_models.model.str.startswith(tuple(a.cv_kinds))].sort_values(key, ascending=False).iloc[0]["model"]
    kind, fset = abl.split(":")
    if not a.no_cv:
        print(f"U-turn ablation uses {abl}")
        y5, _ = encode_labels(meta, D["feats"], D["feat_names"], True)
        folds, _ = cv_folds(cfg, train_runs + val_runs)
        size = results[abl][1]["size"]
        acc5, acc6 = [], []
        y6, _ = encode_labels(meta, D["feats"], D["feat_names"], False)
        for held in folds:
            tr = [x for x in train_runs + val_runs if x not in held]
            _, r5 = fit_eval(cfg, D, y5, kind, fset, tr, held, None, class_list(True), True, fixed=size)
            _, r6 = fit_eval(cfg, D, y6, kind, fset, tr, held, None, class_list(False), False, fixed=size)
            acc5.append(r5["post"]["accuracy"]); acc6.append(r6["post"]["accuracy"])
        gain = np.mean(acc5) - np.mean(acc6)
        spread = np.std(np.array(acc5) - np.array(acc6))
        drop_uturn = gain > max(0.02, 2 * spread)
        uturn = dict(acc_with_uturn=np.mean(acc6), acc_without_uturn=np.mean(acc5), gain=gain, spread=spread,
                     recommend_remove_uturn=bool(drop_uturn))
        print(f"\nU-turn ablation (CV accuracy): with u_turn {np.mean(acc6):.3f}, without {np.mean(acc5):.3f} "
              f"-> gain {gain:+.3f} (spread {spread:.3f}) -> {'REMOVE u_turn' if drop_uturn else 'KEEP u_turn'}")
        json.dump(uturn, open(od / "uturn_ablation.json", "w"), indent=2)

    if not a.save:
        tab.to_csv(od / f"comparison_T{T}.csv", index=False)
    # ---- save selected + sensor-only reference (trained on train rides, early-stopped on val)
    saves = [(best, "event_model.pkl"), (sensor_best.iloc[0]["model"] if len(sensor_best) else None, "sensor_model.pkl")]
    if a.save:
        saves = [tuple(x.split("=")) for x in a.save]
    for name, fname in saves:
        if name is None:
            continue
        model, r = results[name]
        bundle = dict(model=model, name=name, T=T, classes=class_list(False), size=r["size"],
                      feat_names=D["feat_names"], val_metrics={k: v for k, v in r["post"].items() if k != "cm"})
        pickle.dump(bundle, open(md / fname, "wb"))
        print(f"saved {md / fname}  ({name})")
    if not a.save:
        json.dump(dict(selected=best, T=T, key=key), open(od / "selected.json", "w"), indent=2)


def _plot_curve(hist, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    h = pd.DataFrame(hist)
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    ax[0].plot(h.epoch, h.train_loss, label="train"); ax[0].plot(h.epoch, h.get("val_loss", np.nan), label="val")
    ax[0].set_title("loss"); ax[0].legend()
    ax[1].plot(h.epoch, h.get("val_f1", np.nan)); ax[1].set_title("val macro-F1")
    fig.suptitle(title); fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)


if __name__ == "__main__":
    main()
