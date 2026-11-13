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

## Phase 2d (video cross-check + tuning of the video detectors)
Now implemented, see "Full pipeline" below (`p2_video_features.py`, then `p2_video_crosscheck.py`).

---

# All commands (quick reference)

Run everything from the repository root:
`cd ~/College/Semester3/ESW/esw-m26-46_technomagic`. Use `venv_ml/bin/python`; the old `venv/` is broken.

There is **no LLM** in this pipeline. "Video analysis" means optical flow (Ananya's
`Code/src/visual_motion.py`) plus frozen DINOv2 image features. One LightGBM model combines them with the
IMU+GPS features.

### Setting up on another laptop (once)

The trained models are used as they are. Nothing below retrains them.

1. **Get the code:** `git pull`. This brings the code, the 3 trained models (`Code/ML/models/*.pkl`), the
   tuned video settings and the score baseline.
2. **Copy the videos.** They are not in git, so copy the ride folders (`camera.h264`, `camera.pts`,
   `imu.csv`, `gps.csv`, …) anywhere, e.g. `~/Downloads/esw_runs/run_…/`.
3. **Tell the code where the videos are** (instead of editing `config.yaml`, which would cause git conflicts).
   Run this in the terminal first, or put it in `~/.bashrc` / `~/.zshrc`:
   ```bash
   export ESW_RUNS_VIDEO=~/Downloads/esw_runs
   ```
   Without it, the default is `~/esw-m26-46_technomagic/runs` (`paths.runs_video` in `config.yaml`).
4. **Create the Python environment.** It needs Python 3.12. Type each command on ONE line (a `\` line
   break works in bash but not in Windows PowerShell or cmd):
   ```
   uv venv -p python3.12 venv_ml
   uv pip install --python venv_ml --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cpu -r Code/ML/requirements.txt
   ```
   - **macOS:** first change `torch==2.15.0+cpu` to `torch==2.15.0` in `requirements.txt` (the `+cpu` builds
     exist only for Linux and Windows).
   - **Plain pip instead of uv:** remove `--index-strategy unsafe-best-match` (it is a uv-only option):
     `python3.12 -m venv venv_ml`, then
     `venv_ml/bin/python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r Code/ML/requirements.txt`
   - **Windows:** use `venv_ml\Scripts\python` instead of `venv_ml/bin/python` everywhere.
   - **Keep the pinned versions.** The models are pickles and may not load with another
     scikit-learn or LightGBM version.
5. **Use internet for the first run.** The DINOv2 image model (88 MB) is not in git and downloads automatically.

### Running on a new ride (every time)

```bash
# 1. sync camera <-> sensors (once per ride; writes synchronized_dataset_v2.csv into the ride folder)
venv_ml/bin/python Code/DataCollector/sync_processor.py $ESW_RUNS_VIDEO/run_20261120T153000
# 2. events + 1-10 score report
venv_ml/bin/python Code/ML/ride_report.py run_20261120T153000
# optional: events only / live-style replay
venv_ml/bin/python Code/ML/predict_ride.py run_20261120T153000
venv_ml/bin/python Code/ML/stream_infer.py --replay run_20261120T153000
```

- **Where rides are found:** by folder name, in the repo's `runs/` or in `$ESW_RUNS_VIDEO`.
- **Results:** `ml_outputs/10_reports/<run>/` (`report.md`, `timeline.png`) and `ml_outputs/09_predictions/<run>/`.
- **First run on a ride:** takes a few minutes for the video features. They are cached in
  `ml_outputs/06_video/`, which is not in git, so each laptop computes its own.
- **No video, or no sync file:** it still runs on IMU+GPS only, and the report says "video used: no".
- **New ride date:** add it to `quality.vehicles` in `config.yaml`, so the vibration-type measurements are
  compared with the right scooter.
- **Don't run `run_all.sh` or `p5_train.py` to analyse new rides.** They retrain and overwrite the models.
- **Ananya's own video pipeline** (`Code/main.py`) also needs `pip install ultralytics` (YOLO).

### Driving report with the 1–10 score for a ride (the main command)
```bash
venv_ml/bin/python Code/ML/ride_report.py runs/run_20261018T174914       # one or more ride folders
cat ml_outputs/10_reports/run_20261018T174914/report.md
```
This runs the whole chain:
1. video features (computed and cached if missing; needs `camera.h264` + `camera.pts` in
   `$ESW_RUNS_VIDEO/<run>`, default `~/esw-m26-46_technomagic/runs/<run>`);
2. IMU+GPS signal cleaning and features;
3. the event model (sensors + video);
4. events → per-event measurements → score + tips + `timeline.png`.

The ride must have an `imu_gps_labelled.csv` or an `imu.csv`.

### Event list only (no score)
```bash
venv_ml/bin/python Code/ML/predict_ride.py run_20261018T174914                            # sensors + video (final model)
venv_ml/bin/python Code/ML/predict_ride.py run_20261018T174914 --model sensor_model.pkl   # IMU+GPS only
venv_ml/bin/python Code/ML/predict_ride.py run_20261018T174914 --model video_model.pkl    # video only
```
Outputs go to `ml_outputs/09_predictions/`, `09_predictions_sensor/` and `09_predictions_video/`.

### Annotated video (best for demos and for checking events by eye)
```bash
venv_ml/bin/python Code/ML/annotate_video.py run_20261018T174914 --start 30 --seconds 100   # or omit both for the whole ride
xdg-open ml_outputs/demo_video/run_20261018T174914_annotated.mp4
```
The video shows, on true sensor time (about 20 s to render 100 s of video):
- **Top banner:**
  - `MODEL:` the event from the final model (IMU + GPS + video), with its confidence;
  - `LABEL:` the hand label, with "match" or "differs";
  - `VIDEO RULES:` what Ananya's camera-only detectors say.
- **"BUMP!"** flashes at every speed bump the model finds.
- **Bottom strip:** the last 10 s of speed, turning rate and vertical jolt. A bump is the spike in the
  green jolt trace.

The file is H.264, so it plays in VLC, a browser (drag it into a Chrome or Firefox tab) or on a phone.
**From the VS Code terminal, players can crash** (`symbol lookup error … libpthread`), because VS Code is a
snap and passes its library paths on. Open the video from a normal terminal (Ctrl+Alt+T) or the Files app
instead, or strip those settings for one command:
`env -u GTK_PATH -u GTK_EXE_PREFIX -u LOCPATH -u GIO_MODULE_DIR vlc <file>`.

**Why this and not `Code/main.py` for bumps:** the camera alone barely sees a small bump. The IMU feels it
as a sharp vertical jolt. On the 4 test rides the final model finds 42 of 48 bumps (F1 0.84), against
0.67 for the tuned camera-only rules.

### Video analysis on its own
```bash
# 1. Ananya's rule-based video pipeline (optical flow + YOLO objects), with the tuned thresholds.
#    --render-video writes an MP4 with the event banner + YOLO boxes; --max-seconds keeps it short.
#    Afterwards undo its side effect on two tracked files: git checkout -- Code/events.csv Code/events.json
#    (YOLO: uv pip install --python venv_ml --no-deps ultralytics ultralytics-thop && uv pip install --python venv_ml psutil polars requests)
V=$ESW_RUNS_VIDEO/run_20261018T174914
venv_ml/bin/python Code/main.py --video $V/camera.h264 --pts $V/camera.pts --max-seconds 120 --render-video --output-dir ml_outputs/demo_video
#    --untuned = her original thresholds, --legacy-bumps = her original bump detector
# 2. Learned video-only model (no IMU/GPS) - see "Event list only" above (--model video_model.pkl)
# 3. Extract/cache video features (optical flow 10 fps + DINOv2 5 fps) for rides
venv_ml/bin/python Code/ML/p2_video_features.py --runs run_20261018T174914
# 4. Re-tune her detectors against the hand labels and print before/after per event type
venv_ml/bin/python Code/ML/p2_video_crosscheck.py
```

### Rebuild / re-evaluate (only needed after new labelled rides or changed settings)
```bash
bash Code/ML/run_all.sh                                   # everything below, in order
venv_ml/bin/python Code/ML/p1_inspect_data.py --runs runs # data quality report
venv_ml/bin/python Code/ML/p2_rule_labels.py --runs runs --run <run>   # IMU rule pre-labels (may write sync files into runs/)
venv_ml/bin/python Code/ML/p4_build_dataset.py            # windows + features
venv_ml/bin/python Code/ML/p5_train.py                    # train + compare models (val + 4-fold CV), saves event/sensor model
venv_ml/bin/python Code/ML/p5_train.py --no-cv --only lgbm:video --save lgbm:video=video_model.pkl   # video-only model
venv_ml/bin/python Code/ML/p7_final_test.py               # ONE-TIME final test -> 07_test/test_report_event_model.txt
venv_ml/bin/python Code/ML/ride_report.py --check         # score all 22 rides + experienced-rider check
venv_ml/bin/python Code/ML/ride_report.py --check --scoring relative   # same with the old relative-only scoring
venv_ml/bin/python Code/ML/ride_report.py --rebuild-baseline          # after retraining
venv_ml/bin/python Code/ML/p3_review_list.py              # labels worth re-checking on video
```

### Demo / Raspberry Pi
```bash
venv_ml/bin/python Code/ML/stream_infer.py --replay run_20261018T174914 [--realtime]   # live-style printout
venv_ml/bin/python Code/ML/bench_pi.py                    # latency; run this on the Pi too
```

### Where to look
| what | file |
|---|---|
| final accuracy | `ml_outputs/07_test/test_report_event_model.txt` |
| video detectors before/after | `ml_outputs/02_prelabels/video_detector_report.txt` |
| model comparison | `ml_outputs/05_models/comparison_T156.csv` |
| ride reports + score check | `ml_outputs/10_reports/<run>/report.md`, `ml_outputs/10_reports/score_check.md` |
| old relative-only scores | `ml_outputs/10_reports_relative/score_check.md` |

---

# Full pipeline (Phases 2d–9)

Recognises **straight, stop, left_turn, right_turn, u_turn, speed_breaker** from the
IMU (104 Hz) + GPS (1 Hz) + camera (30 fps) of a ride. Everything lives in `Code/ML/`.
Generated files go to `ml_outputs/` (git-ignored). Nothing in `runs/` is ever modified.

## 1. One-time setup

The old `venv/` is broken (it was created for Python 3.12 but now points at 3.14 and has no pip),
so the ML code has its own environment, `venv_ml/` (CPU-only PyTorch, about 2 GB):

```bash
cd ~/College/Semester3/ESW/esw-m26-46_technomagic
uv venv -p python3.12 venv_ml
uv pip install --python venv_ml --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cpu -r Code/ML/requirements.txt
```

The videos are read from `~/esw-m26-46_technomagic/runs/<run>/` (the `.h264` and `camera.pts` files).
Change `paths.runs_video` in `config.yaml` if they live somewhere else.

## 2. Run everything

```bash
bash Code/ML/run_all.sh
```

Or run one step at a time. Each script prints what it is doing.

| Step | Command | Time | What you get |
|---|---|---|---|
| 1 | `venv_ml/bin/python Code/ML/p1_inspect_data.py --runs runs` | 1 min | `ml_outputs/01_inspect/` (teammate's Phase 1) |
| 2 | `venv_ml/bin/python Code/ML/p2_video_features.py` | 20–40 min the first time, then cached | `ml_outputs/06_video/`: optical flow + DINOv2 per ride, on true frame times |
| 2c | `venv_ml/bin/python Code/ML/p2_video_crosscheck.py` | 5–10 min | `ml_outputs/02_prelabels/video_detector_report.txt`: before/after for **every** video event type; tuned thresholds in `models/video_detector_params.json` |
| 4 | `venv_ml/bin/python Code/ML/p4_build_dataset.py` | 1 min | `ml_outputs/04_dataset/`: 1.5 s windows, features, labels, split |
| 5/6 | `venv_ml/bin/python Code/ML/p5_train.py` | 10–30 min | `ml_outputs/05_models/`: comparison table, confusion matrices, `models/event_model.pkl` |
| 7 | `venv_ml/bin/python Code/ML/p7_final_test.py` | 1 min | `ml_outputs/07_test/test_report_event_model.txt`: **final accuracy** |
| 10 | `venv_ml/bin/python Code/ML/ride_report.py runs/run_20261018T174914` | 15 s per ride | `ml_outputs/10_reports/<run>/report.md`: **riding-quality score 1–10**, per-category scores, tips, worst moments |
| 9 | `venv_ml/bin/python Code/ML/predict_ride.py run_20261018T174914` | 1 min per ride | `ml_outputs/09_predictions/<run>/events.csv` + `timeline.png` |
| 8 | `venv_ml/bin/python Code/ML/stream_infer.py --replay run_20261018T174914` | about real time | live-style event printout (ring buffer) |
| 8 | `venv_ml/bin/python Code/ML/bench_pi.py` | 1 min | latency numbers. **Run this on the Pi too** |

Every threshold and setting (window length, split, model size, U-turn degrees, …) is in
`Code/ML/config.yaml`.

## 3. What each step does (plain English)

1. **Clean the signals.** The IMU is resampled to an exact 104 Hz grid and low-pass filtered.
   It is then rotated into the bike's frame, using gravity while standing for "up" and the GPS
   acceleration for "forward", which gives forward/sideways/up acceleration and roll/pitch/yaw rate.
   Turning rate = yaw rate. Heading change = integrated yaw.
2. **Video.** Each video is decoded once. Every frame gets its true time from `camera.pts`, which fixes
   the 6–12 s drift caused by dropped frames.
   - Ananya's optical-flow analyser (`Code/src/visual_motion.py`, unchanged) gives camera yaw/pitch
     rate at 10 fps. It is cheap enough for the Pi.
   - A frozen DINOv2-small image model turns 5 frames per second into 384-number "scene descriptions".
3. **Windows.** Each ride is cut into 1.5 s windows, one every 0.5 s.
   - A window counts as `speed_breaker` if a bump lies within ±0.4 s of its centre. Otherwise it takes
     the label at its centre.
   - Windows with an IMU gap are not used.
   - The 6 vibration rides are used for training only, and never for bumps.
4. **Models**, compared on the validation rides and with 4-fold cross-validation by ride:
   - LightGBM on hand-made features: sensor-only, sensor + optical flow, sensor + all video, video-only.
   - The paper2 Transformer (TST): sensor-only, and fusion with optical flow + DINOv2 frames.
     The fusion version uses video dropout, so it still works when the camera fails.
5. **Selection.** Video is a requirement, so the final model is the video-using model with the best
   cross-validated macro-F1. The sensor-only result is reported next to it, so you can see what the
   camera adds.
6. **Events.** Window guesses are smoothed by majority vote and merged into intervals. Then the
   **U-turn rule** runs on each turn bout:
   - total heading change ≥ 140° → `u_turn`
   - an `u_turn` with < 90° → `left_turn` / `right_turn`
7. **Test.** The 4 test rides are used once, at the end. That is the number for the presentation.

## 4. Live on the Pi

Copy these to the Pi:
- `Code/ML/` (including `models/event_model.pkl`)
- `Code/src/`

Then install on the Pi:

```bash
pip install numpy scipy pandas pyyaml lightgbm opencv-python-headless
```

Add torch + transformers too, if the chosen model uses DINOv2.

`stream_infer.py` keeps the last 20 s of IMU in a ring buffer and classifies every 0.5 s.
It reports each event 6.5 s after the moment, because the model needs to see the whole turn.
`--replay <run>` runs the identical code on a recorded ride, for the demo.

## 5. Video event detectors (Ananya's `Code/main.py` pipeline): all events tuned

Every threshold in `Code/src/*_detector.py` was hand-picked, so each event type came out
"too many" on some roads and "too few" on others. `p2_video_crosscheck.py` fixes this with data.
It keeps her detector logic unchanged and only chooses the numbers.

- **Yaw calibration:** the camera's yaw rate is rescaled to match the IMU gyro. Her turn angles
  assumed a 70° field of view, and leaning also distorts them.
- **Stops / turns / U-turns:** a random search over her StopDetector and TurnDetector thresholds,
  scored against the hand labels on the train rides.
- **Speed bumps:** `AdaptiveSpeedBumpDetector` (added to `Code/src/speed_bump_detector.py`; her class
  is kept). It scores each pitch "kick" against the local road-noise level of the surrounding 20 s,
  ignores hard turns and standing still, and keeps one detection per crossing.
  `bump_pr_curve.png` shows the too-many/too-few trade-off.
- **Report:** `ml_outputs/02_prelabels/video_detector_report.txt` gives before vs after per event
  type on the val/test rides.

To use the tuned settings in her pipeline:

```bash
python Code/main.py --video <camera.h264> --pts <camera.pts>
```

- `--pts` makes it use the true frame times (fixes the 6–12 s drift).
- It loads `Code/ML/models/video_detector_params.json` automatically.
- `--untuned` brings back the original thresholds, and `--legacy-bumps` brings back her bump detector.

## 6. Riding-quality score (1–10) and post-ride report

```bash
venv_ml/bin/python Code/ML/ride_report.py runs/run_20261018T174914
```

This follows the project spec ("Riding quality" in `Presentation/ESW_progress.pdf`).

1. Events are recognised.
2. Each event is measured:
   - **smoothness:** jerk while riding straight;
   - **braking:** peak deceleration before stops;
   - **starting:** peak acceleration after stops;
   - **turns:** sideways g-force, steering jerk, and entry speed (entry speed is shown, not scored);
   - **speed breakers:** crossing speed, vertical jolt.
3. Each measurement is scored 1–10 (`config.yaml` → `quality:`):
   - **Braking, starting and turn g-force use absolute limits:** 10 at or below the "fine" limit,
     1 at or above the "harsh" limit. The report also counts harsh events per km.
   - **Smoothness, steering jerk and speed-breaker measurements are relative:** they are compared
     with the same measurement over all events of the 22 recorded rides (10 = smoother than all,
     5 = typical, 1 = rougher than all). Vehicle-dependent measurements are compared only with
     rides on the same scooter.
4. The overall score is a weighted mean of the categories. On the 6 vibration rides, only braking
   and starting can be measured, so their score is marked **PARTIAL** and not ranked.

**Why hybrid and not purely relative:** with relative-only scoring, the rider the team named as
experienced (`run_20261018T165607`) ranked 17/22. They ride faster and more decisively, yet are among
the smoothest and the slowest over speed breakers. Relative scoring treats "different from the group"
as "bad". With hybrid scoring they rank 7/16 among the fully measured rides.
`ride_report.py --check` reproduces this (`--scoring relative` for the old way).

The limits (0.15/0.30 g braking and starting, 0.20/0.35 g sideways) are assumptions based on car
telematics, and GPS speed smooths short peaks. Please treat them as settings, not facts. The score is
not validated against human ratings yet.
