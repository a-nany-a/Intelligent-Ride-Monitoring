# ML pipeline scripts

Run commands from the project root (containing `Code/` and `runs/`).

## Phase 1
```bash
python3 Code/ML/p1_inspect_data.py --runs runs
```
Outputs: `ml_outputs/01_inspect/data_quality_report.txt`, `data_quality_report.json`,
`run_inventory.csv`, `usable_recordings.csv`, and `data_quality_summary.md`.

## Phase 2
```bash
python3 Code/ML/p2_rule_labels.py --runs runs
```
One run: `python3 Code/ML/p2_rule_labels.py --runs runs --run run_YYYYMMDDTHHMMSS`
Regenerate synchronized files first: add `--force-sync`.

The combined `ml_outputs/02_prelabels/rule_labels.csv` uses exactly
`ride_id,label,start_s,end_s`. Thresholds are read from `config.yaml`.
`class_counts.txt` is plain text. These are candidate labels, not ground truth.

## Not yet implemented
`p2_video_crosscheck.py` remains an integration placeholder. The existing video
pipeline must be adapted to use actual `camera.pts` timestamps before video
labels or IMU-versus-video agreement can be reported.
