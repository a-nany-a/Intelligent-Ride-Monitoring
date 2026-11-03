#!/usr/bin/env python3
"""Generate candidate riding-event intervals from synchronized IMU/GPS data."""
from __future__ import annotations
import argparse, csv, subprocess, sys
from pathlib import Path
from common.event_rules import detect

def load_config(path: Path) -> dict:
    try:
        import yaml
        with path.open(encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except ImportError:
        # Parse the simple nested scalar YAML used by config.yaml without an extra dependency.
        data, section, subsection = {}, None, None
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if not line.strip(): continue
            indent, item = len(line)-len(line.lstrip()), line.strip()
            if item.endswith(":"):
                key = item[:-1]
                if indent == 0: section, subsection = key, None; data[section] = {}
                elif indent == 2 and section: subsection = key; data[section][subsection] = {}
            elif ":" in item:
                key, value = map(str.strip, item.split(":", 1))
                value = value.strip("'\\\"")
                try: value = float(value) if "." in value else int(value)
                except ValueError: pass
                if indent == 0: data[key] = value
                elif section and subsection: data[section][subsection][key] = value
        return data

def sync_input(run_dir: Path, force=False) -> Path:
    synced, report = run_dir/"imu_camera_synced_v2.csv", run_dir/"sync_report_v2.json"
    if force or not synced.exists() or not report.exists():
        processor = Path(__file__).resolve().parents[1]/"DataCollector"/"sync_processor.py"
        result = subprocess.run([sys.executable, str(processor), str(run_dir)], capture_output=True, text=True)
        if result.returncode or not synced.exists():
            raise RuntimeError((result.stderr or result.stdout or "Synchronization failed").strip())
    return synced

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", type=Path, default=Path("runs"))
    p.add_argument("--run")
    p.add_argument("--force-sync", action="store_true")
    p.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    a = p.parse_args()
    root = a.runs.expanduser().resolve()
    if not root.is_dir(): p.error(f"Runs directory does not exist: {root}")
    runs = [root/a.run] if a.run else sorted(x for x in root.glob("run_*") if x.is_dir())
    if not runs or any(not x.is_dir() for x in runs): p.error("No matching run directories found")
    config = load_config(a.config.resolve())
    out = Path("ml_outputs/02_prelabels"); out.mkdir(parents=True, exist_ok=True)
    all_events, failures = [], []
    for run in runs:
        try:
            source = sync_input(run, a.force_sync)
            with source.open(newline="", encoding="utf-8-sig") as f: rows = list(csv.DictReader(f))
            for event in detect(rows, config):
                all_events.append({"ride_id": run.name, "label": event["label"],
                                   "start_s": event["start_s"], "end_s": event["end_s"]})
            print(f"[OK] {run.name}")
        except Exception as e:
            failures.append((run.name, str(e))); print(f"[ERROR] {run.name}: {e}", file=sys.stderr)
    fields = ["ride_id", "label", "start_s", "end_s"]
    with (out/"rule_labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(all_events)
    labels = ("straight", "stop", "start", "left_turn", "right_turn", "u_turn", "speed_breaker")
    lines = ["Rule-based candidate interval counts", f"Runs discovered: {len(runs)}",
             f"Runs processed: {len(runs)-len(failures)}", f"Runs failed: {len(failures)}", ""]
    lines += [f"{label}: {sum(x['label']==label for x in all_events)}" for label in labels]
    if failures: lines += ["", "Failures:"] + [f"- {name}: {msg}" for name,msg in failures]
    lines += ["", "Candidate labels only; validate against existing human annotations.", ""]
    (out/"class_counts.txt").write_text("\\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(all_events)} intervals to {out/'rule_labels.csv'}")
    return 1 if failures else 0

if __name__ == "__main__": raise SystemExit(main())
