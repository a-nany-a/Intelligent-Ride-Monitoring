"""Run the model LIVE while sensor_logger.py is recording, and save the ride report on the Pi.

Started automatically by the logger:   python3 Code/DataCollector/sensor_logger.py --duration 600 --live-model
Or by hand next to a running logger:   python3 Code/ML/live_ride.py --run-dir runs/run_20261120T153000
Or wait for the next ride to start:    python3 Code/ML/live_ride.py --wait-latest runs
Test on a recorded ride (simulated):   python3 Code/ML/live_ride.py --simulate runs/run_20261018T174914 --speed 20

What it does while the ride is being recorded:
  * follows <run>/imu.csv as the logger writes it (the logger flushes it every second)
  * feeds every sample into the streaming classifier (ring buffer, one decision every 0.5 s; an event is
    known ~6.5 s after it happens because the model looks at 12 s around each moment)
  * prints each event and appends it to <run>/live_events.csv
  * every --report-every seconds rewrites <run>/report.md (+ report.json, event_metrics.csv) for the
    ride so far, marked "LIVE, ride in progress"
When the logger reports the ride as finished (status.json phase complete / stopped / failed), or imu.csv
stops growing for --idle-timeout seconds, it writes the FINAL report.md into the run folder:
  * events from the whole ride (batch pass, so the first 30 s used to learn the mounting are included)
  * gaps to people / vehicles from the finished video if config quality.proximity.on_pi is true and
    ultralytics is installed (slow on the Pi, roughly the length of the ride at 1 frame per second)
The default model is sensor_model.pkl (IMU + GPS): the camera is busy recording on the Pi.
"""
from __future__ import annotations

import argparse
import json
import pickle
import shutil
import signal
import sys
import time
from datetime import timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.data import load_config, ride_from_arrays  # noqa: E402
from common.dataset import build_ride  # noqa: E402
from common.events import heading_change, postprocess  # noqa: E402
from common.scoring import event_metrics, ride_start_utc, score_ride, write_report  # noqa: E402
from common.streaming import StreamClassifier  # noqa: E402

DONE_PHASES = {"complete", "stopped", "failed"}
COLS = ["elapsed_ns", "utc_time", "ax_g", "ay_g", "az_g", "gx_deg_s", "gy_deg_s", "gz_deg_s", "gps_speed_kmh", "imu_read_ok"]


class ImuTail:
    """Reads the lines appended to imu.csv since the last call (keeps a partial last line for later)."""

    def __init__(self, path: Path):
        self.path, self.pos, self.header, self.rest = path, 0, None, ""

    def read(self) -> pd.DataFrame:
        if not self.path.exists():
            return pd.DataFrame()
        with self.path.open("r", newline="") as f:
            f.seek(self.pos)
            chunk = f.read()
            self.pos = f.tell()
        if not chunk:
            return pd.DataFrame()
        text = self.rest + chunk
        lines = text.split("\n")
        self.rest = lines.pop()                       # incomplete last line (or "")
        if self.header is None and lines:
            self.header = lines.pop(0).split(",")
        rows = [ln.split(",") for ln in lines if ln.strip()]
        rows = [r for r in rows if len(r) == len(self.header)]
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows, columns=self.header)
        out = pd.DataFrame({"elapsed_s": pd.to_numeric(df["elapsed_ns"], errors="coerce") / 1e9,
                            "utc_time": df.get("utc_time")})
        for c in COLS[2:]:
            out[c] = pd.to_numeric(df[c], errors="coerce") if c in df else np.nan
        # GPS speed only counts with a valid fix (the logger writes 0.0 / empty with status NO_FIX)
        if "gps_status" in df:
            out["gps_ok"] = (df["gps_status"].str.strip() == "VALID").to_numpy()
        else:
            out["gps_ok"] = out["gps_speed_kmh"].notna().to_numpy()
        out.loc[~out["gps_ok"], "gps_speed_kmh"] = np.nan
        return out.dropna(subset=["elapsed_s", "ax_g"])


def phase(status_path: Path | None):
    try:
        return json.load(open(status_path)).get("phase") if status_path else None
    except Exception:
        return None


def video_offset(run_dir: Path):
    f = run_dir / "synchronized_dataset_v2.csv"
    if not f.exists():
        return None
    s = pd.read_csv(f, usecols=["video_time_s", "elapsed_s"], nrows=2000)
    return float(np.median(s["elapsed_s"] - s["video_time_s"]))


def batch_events(cfg, bundle, run, data, offset=None):
    """Whole-ride (so far) recognition, same steps as predict_ride.py, from the samples read so far."""
    d = data[data.imu_read_ok.fillna(1) == 1].sort_values("elapsed_s").drop_duplicates("elapsed_s")
    ts = d.elapsed_s.to_numpy(float)
    spd = d.gps_speed_kmh.ffill().fillna(0).to_numpy(float)
    ride = ride_from_arrays(cfg, run, ts, d[["ax_g", "ay_g", "az_g"]].to_numpy(float),
                            d[["gx_deg_s", "gy_deg_s", "gz_deg_s"]].to_numpy(float), spd, video_offset=offset,
                            gps_ok=d["gps_ok"].to_numpy(bool) if "gps_ok" in d else None)
    b = build_ride(cfg, run, bundle["T"], ride=ride)
    if not len(b["meta"]):
        return ride, pd.DataFrame(columns=["label", "start_s", "end_s", "confidence"])
    data_in = dict(X=b["Xw"], feats=b["feats"].to_numpy(np.float32), dino=b["dino_seq"], dino_mask=b["dino_mask"],
                   dino_mean=np.full((len(b["Xw"]), 384), np.nan, np.float32))
    P = bundle["model"].predict_proba(data_in)
    cs = b["meta"]["centre_s"].to_numpy()
    lab = np.array(bundle["classes"], dtype=object)[P.argmax(1)]
    evs, _ = postprocess(ride, cs, lab, cfg, P.max(1))
    rows = [dict(label=e["label"], start_s=round(e["start_s"], 2), end_s=round(e["end_s"], 2),
                 confidence=round(e["confidence"], 3),
                 video_time_s=round(e["start_s"] - offset, 2) if offset is not None else None,
                 heading_change_deg=round(heading_change(ride, e["start_s"], e["end_s"], 0.0), 1)) for e in evs]
    return ride, pd.DataFrame(rows)


def write_ride_report(cfg, bundle, base, run_dir, data, live, proximity=False):
    run = run_dir.name
    offset = None if live else video_offset(run_dir)
    ride, ev = batch_events(cfg, bundle, run, data, offset)
    notes, gaps = [], None
    if live:
        notes.append("Report of the ride so far; it is replaced by the final report when the ride ends.")
    elif proximity:
        from common.proximity import gaps_for_ride
        gaps = gaps_for_ride(cfg, run, offset, fps=cfg["quality"]["proximity"].get("fps_pi", 1.0), video_dir=run_dir)
        if gaps is None:
            notes.append("Gaps to people/vehicles were not measured (no video, no camera sync or no ultralytics).")
    else:
        notes.append("Gaps to people/vehicles were not measured on this device (config quality.proximity.on_pi).")
    em = event_metrics(ride, ev.to_dict("records"), cfg, gaps)
    res = score_ride(cfg, base, run, em, cfg["quality"].get("scoring", "safety"))
    t0 = ride_start_utc(data)
    path = write_report(cfg, run_dir, run, ride, ev, res, has_video=False, t0_utc=t0, notes=notes, base=base, live=live)
    ev.to_csv(run_dir / "events.csv", index=False)
    return res, path


def follow(cfg, bundle, base, run_dir: Path, status_path: Path | None, report_every: float, idle_timeout: float,
           poll: float = 0.5):
    tail = ImuTail(run_dir / "imu.csv")
    sc = StreamClassifier(cfg, bundle)
    parts, next_step, next_report, last_growth = [], None, None, time.time()
    live_csv = run_dir / "live_events.csv"
    tz = timezone(timedelta(hours=cfg["quality"].get("report_timezone_hours", 5.5)))
    t0 = None                                     # UTC time of elapsed_s = 0 (from imu.csv utc_time)
    stop = {"now": False}
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.update(now=True))
    print(f"[live] following {run_dir}/imu.csv  (model {bundle['name']}, report every {report_every:g} s)", flush=True)
    while not stop["now"]:
        new = tail.read()
        if len(new):
            last_growth = time.time()
            parts.append(new)
            if t0 is None:
                t0 = ride_start_utc(new)
            ts = new.elapsed_s.to_numpy()
            acc = new[["ax_g", "ay_g", "az_g"]].to_numpy(float)
            gyr = new[["gx_deg_s", "gy_deg_s", "gz_deg_s"]].to_numpy(float)
            spd = new.gps_speed_kmh.to_numpy(float)
            last_spd = getattr(sc, "_last_spd", 0.0)
            for i in range(len(ts)):
                if np.isfinite(spd[i]):
                    last_spd = spd[i]
                sc.push_imu(ts[i], acc[i], gyr[i], last_spd)
                if next_step is None:
                    next_step, next_report = ts[i] + 0.5, ts[i] + report_every
                if ts[i] >= next_step:
                    next_step += 0.5
                    for e in sc.step(ts[i]):
                        clock = lambda x: (t0 + timedelta(seconds=float(x))).astimezone(tz).strftime("%H:%M:%S") if t0 else "--:--:--"
                        e = {**e, "start_clock": clock(e["start_s"]), "end_clock": clock(e["end_s"])}
                        pd.DataFrame([e]).to_csv(live_csv, mode="a", header=not live_csv.exists(), index=False)
                        if True:                  # print every segment, straight included
                            print(f"[live] {e['end_clock']}  {e['label']:13s} finished  "
                                  f"({e['start_clock']}-{e['end_clock']}, {e['start_s']:.1f}-{e['end_s']:.1f} s) "
                                  f"conf {e['confidence']:.2f}", flush=True)
            sc._last_spd = last_spd
            if ts[-1] >= next_report:
                next_report = ts[-1] + report_every
                try:
                    res, path = write_ride_report(cfg, bundle, base, run_dir, pd.concat(parts), live=True)
                    print(f"[live] {ts[-1] / 60:.1f} min: score so far {res['overall']:.1f}/10 -> {path}", flush=True)
                except Exception as ex:          # never stop following because of a report problem
                    print(f"[live] report failed: {ex}", flush=True)
        else:
            ph = phase(status_path)
            if ph in DONE_PHASES and time.time() - last_growth > 2:
                print(f"[live] logger finished (phase {ph})", flush=True)
                break
            if parts and time.time() - last_growth > idle_timeout:
                print(f"[live] imu.csv has not grown for {idle_timeout:g} s, finishing", flush=True)
                break
            time.sleep(poll)
    return pd.concat(parts) if parts else pd.DataFrame(), sc


def wait_for_finalized(run_dir: Path, status_path: Path | None, timeout: float = 120):
    """The logger writes the camera sync file after recording stops; wait for it (for proximity)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if phase(status_path) in DONE_PHASES or status_path is None:
            return
        time.sleep(1)


def simulate(src: Path, dst_root: Path, speed: float):
    """Copy a recorded ride's imu.csv into a new run folder line by line at `speed` x real time (test only)."""
    run_dir = dst_root / f"{src.name}_livetest"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    lines = (src / "imu.csv").read_text().splitlines()
    for f in ("camera.pts", "synchronized_dataset_v2.csv", "manifest.json"):
        if (src / f).exists():
            shutil.copy(src / f, run_dir / f)
    status = run_dir / "status.json"
    json.dump({"phase": "recording"}, open(status, "w"))

    def writer():
        with (run_dir / "imu.csv").open("w") as f:
            f.write(lines[0] + "\n")
            t_prev = None
            idx = lines[0].split(",").index("elapsed_ns")
            for ln in lines[1:]:
                t = float(ln.split(",")[idx]) / 1e9
                if t_prev is not None and t - t_prev > 0:
                    time.sleep((t - t_prev) / speed)
                t_prev = t
                f.write(ln + "\n")
                f.flush()
        json.dump({"phase": "complete"}, open(status, "w"))

    import threading
    th = threading.Thread(target=writer, daemon=True)
    th.start()
    return run_dir, status


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path)
    ap.add_argument("--wait-latest", type=Path, help="wait for a new run_* folder under this directory")
    ap.add_argument("--simulate", type=Path, help="TEST: replay a recorded ride folder as if it were being recorded")
    ap.add_argument("--speed", type=float, default=10.0, help="--simulate speed-up factor")
    ap.add_argument("--status", type=Path, help="logger status.json (default <run-dir>/status.json)")
    ap.add_argument("--model", default="sensor_model.pkl")
    ap.add_argument("--report-every", type=float, default=60.0, help="seconds of ride between live reports")
    ap.add_argument("--idle-timeout", type=float, default=20.0)
    ap.add_argument("--no-proximity", action="store_true", help="skip the video gap check in the final report")
    a = ap.parse_args()
    cfg = load_config()
    bundle = pickle.load(open(Path(cfg["paths"]["models"]) / a.model, "rb"))
    base = json.load(open(Path(cfg["paths"]["models"]) / "quality_baseline.json"))
    status = a.status
    if a.simulate:
        run_dir, status = simulate(a.simulate, Path(cfg["paths"]["outputs"]) / "12_live_test", a.speed)
    elif a.wait_latest:
        before = set(a.wait_latest.glob("run_*"))
        print(f"[live] waiting for a new ride folder in {a.wait_latest} ...", flush=True)
        while True:
            new = sorted(set(a.wait_latest.glob("run_*")) - before)
            if new:
                run_dir = new[-1]
                break
            time.sleep(1)
    elif a.run_dir:
        run_dir = a.run_dir
    else:
        ap.error("give --run-dir, --wait-latest or --simulate")
    status = status or (run_dir / "status.json")
    data, sc = follow(cfg, bundle, base, run_dir, status, a.report_every, a.idle_timeout)
    if not len(data):
        sys.exit("[live] no IMU data was recorded")
    wait_for_finalized(run_dir, status)
    prox = (not a.no_proximity) and cfg["quality"]["proximity"].get("on_pi", True)
    res, path = write_ride_report(cfg, bundle, base, run_dir, data, live=False, proximity=prox)
    lat = np.array(sc.latency_ms) if sc.latency_ms else np.array([np.nan])
    print(f"[live] FINAL score {res['overall']:.1f}/10 ({res['n_harsh']} harsh, {res['n_critical']} critical); "
          f"live step latency median {np.nanmedian(lat):.0f} ms -> {path}", flush=True)


if __name__ == "__main__":
    main()
