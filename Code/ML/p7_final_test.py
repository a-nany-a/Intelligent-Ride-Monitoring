"""Phase 7 - the ONE-TIME evaluation on the held-out TEST rides.

Loads the model chosen in p5_train.py, optionally retrains it on train+val rides with
the same size (--retrain, plan G7 option), and reports on the 4 test rides:
accuracy, macro-F1, per-class precision/recall, confusion matrix, event-level detection,
failure_examples.csv (with VIDEO time to jump to).  Do not tune anything after this.

Output: ml_outputs/07_test/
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
from common.data import load_config, out_dir  # noqa: E402
from common.evaluate import encode_labels, get_ride, load_dataset, plot_confusion, postprocessed, subset, window_metrics  # noqa: E402
from common.models import make_model  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="pickle in Code/ML/models (default event_model.pkl)")
    ap.add_argument("--retrain", action="store_true", help="retrain on train+val before testing")
    a = ap.parse_args()
    cfg = load_config()
    md = Path(cfg["paths"]["models"])
    od = out_dir(cfg, "07_test")
    reports = {}
    for fname in ([a.model] if a.model else ["event_model.pkl", "sensor_model.pkl"]):
        bundle = pickle.load(open(md / fname, "rb"))
        T, classes, name = bundle["T"], bundle["classes"], bundle["name"]
        D = load_dataset(cfg, T)
        meta = D["meta"]
        y, _ = encode_labels(meta, D["feats"], D["feat_names"], False)
        model = bundle["model"]
        if a.retrain:
            kind, fset = name.split(":")
            model = make_model(kind, cfg, fset, len(classes))
            if kind == "lgbm":
                model.cfg = dict(cfg); model.cfg["lightgbm"] = dict(cfg["lightgbm"], n_estimators=bundle["size"])
            else:
                model.cfg = dict(cfg); model.cfg["tst"] = dict(cfg["tst"], epochs=bundle["size"])
            trm = meta.split.isin(["train", "val"]).to_numpy() & meta.train_ok.to_numpy() & (y >= 0)
            model.fit(subset(D, trm, y), None, D["feat_names"])
        tm = (meta.split == "test").to_numpy() & meta.eval_ok.to_numpy() & (y >= 0)
        te = subset(D, tm, y)
        P = model.predict_proba(te)
        raw = window_metrics(te["y"], P.argmax(1), classes)
        post_p, ev = postprocessed(cfg, te, P, classes)
        post = window_metrics(te["y"], post_p, classes)
        tag = fname.replace(".pkl", "")
        plot_confusion(post["cm"], classes, od / f"confusion_test_{tag}.png", f"TEST rides - {name}")

        lines = [f"MODEL {name}   (window {T} samples = {T / cfg['signal']['fs']:.1f}s, "
                 f"{'retrained on train+val' if a.retrain else 'trained on train rides'})",
                 f"test rides: {', '.join(sorted(te['meta'].run.unique()))}   windows: {len(te['y'])}",
                 "",
                 f"ACCURACY  (after smoothing + U-turn rule): {post['accuracy']:.1%}   <-- professor target >= 75%",
                 f"MACRO-F1  (fair average over 6 classes):   {post['macro_f1']:.3f}",
                 f"raw window accuracy (no smoothing):          {raw['accuracy']:.1%}   macro-F1 {raw['macro_f1']:.3f}",
                 "", f"{'class':15s}{'precision':>10s}{'recall':>8s}{'F1':>7s}{'windows':>9s}   events found"]
        for i, c in enumerate(classes):
            e = ev.get(c)
            es = f"{e['found']}/{e['n_true']} found, {e['n_pred'] - e['correct_pred']} false alarms" if e else "-"
            lines.append(f"{c:15s}{post['precision'][c]:10.2f}{post['recall'][c]:8.2f}{post['f1'][c]:7.2f}"
                         f"{int((te['y'] == i).sum()):9d}   {es}")
        lines += ["", "confusion matrix (rows = true, cols = predicted):",
                  pd.DataFrame(post["cm"], index=classes, columns=classes).to_string()]
        txt = "\n".join(lines)
        print(txt + "\n")
        (od / f"test_report_{tag}.txt").write_text(txt)
        reports[tag] = dict(name=name, accuracy=post["accuracy"], macro_f1=post["macro_f1"],
                            raw_accuracy=raw["accuracy"], recall=post["recall"], precision=post["precision"],
                            events=ev)

        # failure examples -> intervals with video time
        if tag == "event_model":
            m = te["meta"].copy()
            m["true"] = np.array(classes)[te["y"]]; m["pred"] = np.array(classes)[post_p]
            m["conf"] = P.max(1)
            m = m.sort_values(["run", "centre_s"])
            rows = []
            for run, g in m.groupby("run"):
                off = get_ride(cfg, run).video_offset
                wrong = (g.true != g.pred).to_numpy()
                gi = g.reset_index(drop=True)
                i = 0
                while i < len(gi):
                    if not wrong[i]:
                        i += 1; continue
                    j = i
                    while j + 1 < len(gi) and wrong[j + 1] and gi.true[j + 1] == gi.true[i] and gi.pred[j + 1] == gi.pred[i]:
                        j += 1
                    rows.append(dict(run=run, start_s=round(gi.t_start[i], 2), end_s=round(gi.t_end[j], 2),
                                     video_time_s=round(gi.t_start[i] - off, 2) if off is not None else None,
                                     true=gi.true[i], predicted=gi.pred[i], confidence=round(gi.conf[i:j + 1].mean(), 2)))
                    i = j + 1
            pd.DataFrame(rows).to_csv(od / "failure_examples.csv", index=False)
    json.dump(reports, open(od / "test_summary.json", "w"), indent=2, default=float)


if __name__ == "__main__":
    main()
