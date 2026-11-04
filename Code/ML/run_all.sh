#!/usr/bin/env bash
# Runs the whole pipeline in order. Safe to re-run: video features are cached.
# Usage (from the repository root):   bash Code/ML/run_all.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=${PY:-venv_ml/bin/python}

echo "== Phase 1: inspect data";                 $PY Code/ML/p1_inspect_data.py --runs runs
echo "== Phase 2: video features (slow first time, ~20-40 min)"; $PY Code/ML/p2_video_features.py
echo "== Phase 2: video detectors cross-check + tuning"; $PY Code/ML/p2_video_crosscheck.py
echo "== Phase 4: windows dataset";              $PY Code/ML/p4_build_dataset.py
echo "== Phase 5/6: train + compare (val + CV)"; $PY Code/ML/p5_train.py
echo "== Phase 7: final test (once)";            $PY Code/ML/p7_final_test.py
echo "== Phase 9: event timelines (test + unlabelled rides)"
$PY Code/ML/predict_ride.py run_20261003T172454 run_20261016T174457 run_20261018T164655 run_20261018T174914
echo "== Riding-quality reports (all labelled rides)"
$PY Code/ML/p5_train.py --no-cv --only lgbm:video --save lgbm:video=video_model.pkl
$PY Code/ML/ride_report.py --rebuild-baseline --check
echo "done - see ml_outputs/"
