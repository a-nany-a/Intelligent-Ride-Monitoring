#!/usr/bin/env python3
""": inspect recording folders and produce a data-quality inventory.

This script is deliberately read-only: it never edits raw recordings or runs the
Phase 2 synchronisation/preprocessing pipeline.

Usage:
  python3 Code/ML/inspect_data.py --runs runs
  python3 Code/ML/inspect_data.py --runs runs --output ml_outputs/01_inspect
  python3 Code/ML/inspect_data.py --runs runs --run run_20261012_120000
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXPECTED_IMU_HZ = 104.0
EXPECTED_GPS_HZ = 1.0
EXPECTED_CAMERA_FPS = 30.0

# A gap larger than this multiple of the median period is counted as a dropped
# interval. We report it rather than silently treating the data as continuous.
GAP_FACTOR = 1.8


def read_json(path: Path) -> tuple[dict[str, Any], str | None]:
    if not path.exists():
        return {}, "missing"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return (value if isinstance(value, dict) else {}), None
    except (OSError, json.JSONDecodeError) as exc:
        return {}, f"invalid JSON: {exc}"


def read_csv_rows(path: Path) -> tuple[list[dict[str, str]], str | None]:
    if not path.exists():
        return [], "missing"
    try:
        with path.open("r", newline="", encoding="utf-8-sig", errors="replace") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                return [], "missing CSV header"
            return list(reader), None
    except OSError as exc:
        return [], str(exc)


def number(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value is None or str(value).strip() == "":
            continue
        try:
            result = float(value)
            if math.isfinite(result):
                return result
        except (TypeError, ValueError):
            continue
    return None


def stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "mean": None, "median": None, "min": None, "max": None, "std": None}
    return {
        "count": len(values), "mean": statistics.fmean(values),
        "median": statistics.median(values), "min": min(values), "max": max(values),
        "std": statistics.stdev(values) if len(values) > 1 else 0.0,
    }


def timestamp_quality(values: list[float], expected_hz: float | None = None) -> dict[str, Any]:
    if len(values) < 2:
        return {"count": len(values), "monotonic": None, "duplicates": 0,
                "non_monotonic": 0, "intervals": {}, "effective_hz": None,
                "large_gaps": 0, "duration_s": 0.0}
    deltas = [b - a for a, b in zip(values, values[1:])]
    positive = [d for d in deltas if d > 0]
    median_period = statistics.median(positive) if positive else None
    large_gaps = sum(1 for d in positive if median_period and d > median_period * GAP_FACTOR)
    return {
        "count": len(values), "monotonic": all(d > 0 for d in deltas),
        "duplicates": sum(d == 0 for d in deltas),
        "non_monotonic": sum(d < 0 for d in deltas),
        "intervals": stats(deltas),
        "effective_hz": (1.0 / statistics.mean(positive)) if positive and statistics.mean(positive) > 0 else None,
        "large_gaps": large_gaps,
        "duration_s": max(0.0, values[-1] - values[0]),
        "expected_hz": expected_hz,
    }


def inspect_imu(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "imu.csv"
    rows, error = read_csv_rows(path)
    if error or not rows:
        return {"present": path.exists(), "rows": len(rows), "error": error or "empty file", "usable": False}
    # The collector's primary clock is sample_mono_ns. Older CSVs may expose
    # elapsed_ns instead; timestamps are converted to seconds for reporting.
    times = []
    for row in rows:
        t = number(row, "sample_mono_ns", "mono_ns", "timestamp_ns")
        if t is None:
            t = number(row, "elapsed_ns")
        if t is not None:
            times.append(t / 1e9)
    required = ("ax_g", "ay_g", "az_g")
    valid_accel = sum(all(number(r, k) is not None for k in required) for r in rows)
    quality = timestamp_quality(times, EXPECTED_IMU_HZ)
    quality["timestamp_rows"] = len(times)
    quality["timestamp_completeness_pct"] = round(100 * len(times) / len(rows), 2)
    quality["valid_accel_rows"] = valid_accel
    quality["accel_completeness_pct"] = round(100 * valid_accel / len(rows), 2)
    effective = quality.get("effective_hz")
    rate_ok = effective is not None and 70 <= effective <= 130
    usable = (len(rows) >= 100 and valid_accel >= 0.95 * len(rows)
              and len(times) >= 0.95 * len(rows) and rate_ok and quality.get("monotonic") is True)
    return {"present": True, "rows": len(rows), "columns": list(rows[0]), "timestamps": quality,
            "usable": usable, "error": None if usable else "IMU data failed one or more basic quality checks"}


def inspect_gps(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "gps.csv"
    rows, error = read_csv_rows(path)
    if error or not rows:
        return {"present": path.exists(), "rows": len(rows), "error": error or "empty file", "usable": False}
    times = []
    valid_fixes = 0
    invalid_coordinates = 0
    for row in rows:
        t = number(row, "arrival_mono_ns", "mono_ns", "timestamp_ns")
        if t is None:
            t = number(row, "elapsed_ns")
        if t is not None:
            times.append(t / 1e9)
        status = str(row.get("status", "")).strip().upper()
        lat = number(row, "latitude", "gps_latitude")
        lon = number(row, "longitude", "gps_longitude")
        if status == "VALID" or (lat is not None and lon is not None):
            if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                valid_fixes += 1
            else:
                invalid_coordinates += 1
    quality = timestamp_quality(times, EXPECTED_GPS_HZ)
    quality["timestamp_rows"] = len(times)
    quality["timestamp_completeness_pct"] = round(100 * len(times) / len(rows), 2)
    quality["valid_fixes"] = valid_fixes
    quality["valid_fix_pct"] = round(100 * valid_fixes / len(rows), 2)
    quality["invalid_coordinate_rows"] = invalid_coordinates
    # GPS can be intermittently unavailable in a recording; report the quality
    # explicitly. A run may still be sensor-only if IMU is sound.
    usable = valid_fixes >= 3 and len(times) >= 0.95 * len(rows) and quality.get("monotonic") is True
    return {"present": True, "rows": len(rows), "columns": list(rows[0]), "timestamps": quality,
            "usable": usable, "error": None if usable else "Too few valid GPS fixes or invalid timestamps"}


def inspect_camera(run_dir: Path) -> dict[str, Any]:
    video = run_dir / "camera.h264"
    pts = run_dir / "camera.pts"
    values: list[float] = []
    pts_error = None
    if pts.exists():
        try:
            for line in pts.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    value = float(line)
                    if math.isfinite(value):
                        values.append(value / 1000.0)  # collector PTS are milliseconds
                except ValueError:
                    continue
        except OSError as exc:
            pts_error = str(exc)
    q = timestamp_quality(values, EXPECTED_CAMERA_FPS)
    video_ok = video.exists() and video.stat().st_size > 0
    pts_ok = len(values) >= 2 and q.get("monotonic") is True
    usable = video_ok and pts_ok
    return {"video_present": video.exists(), "video_bytes": video.stat().st_size if video.exists() else 0,
            "pts_present": pts.exists(), "pts_frames": len(values), "pts": q,
            "metadata_present": (run_dir / "camera_metadata.txt").exists(),
            "stderr_log_present": (run_dir / "camera.stderr.log").exists(),
            "usable": usable, "error": pts_error or (None if usable else "Video or valid camera.pts is missing")}


def inspect_health(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "health.csv"
    rows, error = read_csv_rows(path)
    if error or not rows:
        return {"present": path.exists(), "rows": len(rows), "error": error or "empty file"}
    temps = [v for r in rows if (v := number(r, "cpu_temp_c", "rpi_cpu_temp_c", "temperature_c")) is not None]
    throttle_values = []
    for row in rows:
        # The collector writes booleans as separate columns and the raw bitmask
        # as a hexadecimal string (e.g. 0x50000).
        explicit = number(row, "under_voltage_now", "throttled_now")
        if explicit is not None:
            throttle_values.append(int(explicit))
            continue
        raw = row.get("throttled_hex", row.get("rpi_throttled_hex", ""))
        try:
            throttle_values.append(int(str(raw), 0))
        except (TypeError, ValueError):
            pass
    return {"present": True, "rows": len(rows), "temperature_c": stats(temps),
            "max_temperature_c": max(temps) if temps else None,
            "throttle_samples_nonzero": sum(v != 0 for v in throttle_values),
            "throttle_values_available": len(throttle_values), "error": None}



def inspect_labels(root: Path, run_dir: Path) -> dict[str, Any]:
    """Count labels for this run from project-level labelled CSV files, if present."""
    counts: dict[str, int] = {}
    sources: list[str] = []
    run_aliases = {run_dir.name.lower(), run_dir.name.replace("_", "").lower()}
    search_roots = {root.resolve(), Path(__file__).resolve().parents[1]}
    csv_paths = sorted({p for search_root in search_roots if search_root.exists() for p in search_root.rglob("*.csv")})
    for csv_path in csv_paths:
        if csv_path.name.lower() in {"imu.csv", "gps.csv", "health.csv", "objects.csv", "events.csv"}:
            continue
        try:
            with csv_path.open("r", newline="", encoding="utf-8-sig", errors="replace") as handle:
                reader = csv.DictReader(handle)
                fields = {f.lower(): f for f in (reader.fieldnames or [])}
                label_key = next((fields[k] for k in ("event_label", "label", "class", "event") if k in fields), None)
                run_key = next((fields[k] for k in ("run_id", "run", "recording_id") if k in fields), None)
                if not label_key:
                    continue
                matched = False
                for row in reader:
                    row_run = str(row.get(run_key, "")).strip().lower() if run_key else ""
                    if run_key and row_run not in run_aliases:
                        # Common timestamped run IDs sometimes differ only by separators.
                        if row_run.replace("_", "") not in run_aliases:
                            continue
                    label = str(row.get(label_key, "")).strip()
                    if label:
                        counts[label] = counts.get(label, 0) + 1
                        matched = True
                if matched:
                    sources.append(str(csv_path))
        except OSError:
            continue
    return {"available": bool(counts), "counts": counts,
            "total_labelled_rows": sum(counts.values()), "sources": sources}


def inspect_run(run_dir: Path, root: Path) -> dict[str, Any]:
    manifest, manifest_error = read_json(run_dir / "manifest.json")
    imu = inspect_imu(run_dir)
    gps = inspect_gps(run_dir)
    camera = inspect_camera(run_dir)
    health = inspect_health(run_dir)
    labels = inspect_labels(root, run_dir)
    warnings: list[str] = []
    errors: list[str] = []
    if manifest_error:
        warnings.append(f"manifest.json: {manifest_error}")
    if not manifest:
        warnings.append("No readable manifest metadata")
    if not imu["usable"]:
        errors.append("IMU missing or failed basic quality checks")
    if not gps["usable"]:
        warnings.append("GPS missing, sparse, or failed basic quality checks")
    if not camera["usable"]:
        warnings.append("Camera video/PTS missing or invalid")
    if health.get("max_temperature_c") is not None and health["max_temperature_c"] >= 80:
        warnings.append("CPU reached 80 C or higher")
    if health.get("throttle_samples_nonzero", 0):
        warnings.append("Power/thermal throttling flags recorded")
    if not imu["usable"]:
        classification = "NOT USABLE"
    elif camera["usable"] and gps["usable"]:
        classification = "USABLE"
    else:
        classification = "USABLE-SENSOR-ONLY"
    return {
        "run": run_dir.name, "path": str(run_dir),
        "manifest": manifest, "manifest_error": manifest_error,
        "imu": imu, "gps": gps, "camera": camera, "health": health, "labels": labels,
        "classification": classification, "warnings": warnings, "errors": errors,
    }


def discover_runs(root: Path) -> list[Path]:
    """Find folders containing at least one known recording artifact."""
    artifacts = {"manifest.json", "imu.csv", "gps.csv", "camera.pts", "camera.h264"}
    candidates = []
    for directory in root.rglob("*"):
        if directory.is_dir() and any((directory / name).exists() for name in artifacts):
            candidates.append(directory)
    # A parent can contain multiple runs; only return folders that themselves
    # contain run artifacts, not arbitrary parent directories.
    return sorted(candidates)


def write_reports(reports: list[dict[str, Any]], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "data_quality_report.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_count": len(reports), "classification_counts": {
            label: sum(r["classification"] == label for r in reports)
            for label in ("USABLE", "USABLE-SENSOR-ONLY", "NOT USABLE")
        }, "runs": reports,
    }, indent=2), encoding="utf-8")

    fields = ["run", "path", "classification", "imu_rows", "imu_effective_hz",
              "gps_rows", "gps_valid_fix_pct", "camera_pts_frames", "camera_duration_s",
              "health_rows", "warning_count", "error_count"]
    with (output / "run_inventory.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for r in reports:
            writer.writerow({
                "run": r["run"], "path": r["path"], "classification": r["classification"],
                "imu_rows": r["imu"].get("rows", 0),
                "imu_effective_hz": (r["imu"].get("timestamps") or {}).get("effective_hz"),
                "gps_rows": r["gps"].get("rows", 0),
                "gps_valid_fix_pct": (r["gps"].get("timestamps") or {}).get("valid_fix_pct"),
                "camera_pts_frames": r["camera"].get("pts_frames", 0),
                "camera_duration_s": (r["camera"].get("pts") or {}).get("duration_s"),
                "health_rows": r["health"].get("rows", 0),
                "warning_count": len(r["warnings"]), "error_count": len(r["errors"]),
            })

    counts = {label: sum(r["classification"] == label for r in reports)
              for label in ("USABLE", "USABLE-SENSOR-ONLY", "NOT USABLE")}
    lines = ["# Recording data inspection", "",
             f"Generated: {datetime.now(timezone.utc).isoformat()}",
             f"Recordings inspected: **{len(reports)}**", "",
             "## Classification summary", "",
             "| Classification | Count |", "|---|---:|"]
    lines.extend(f"| {label} | {count} |" for label, count in counts.items())
    lines += ["", "## Per-recording results", "",
              "| Recording | Classification | IMU rows | GPS valid fixes | Camera PTS frames | Labelled rows | Warnings |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for r in reports:
        gps_pct = (r["gps"].get("timestamps") or {}).get("valid_fix_pct")
        lines.append(f"| {r['run']} | {r['classification']} | {r['imu'].get('rows', 0)} | "
                     f"{gps_pct if gps_pct is not None else '—'}% | {r['camera'].get('pts_frames', 0)} | {r['labels'].get('total_labelled_rows', 0)} | {len(r['warnings'])} |")
    lines += ["", "## Warnings and errors", ""]
    for r in reports:
        if not r["warnings"] and not r["errors"]:
            continue
        lines.append(f"### {r['run']}")
        lines.extend(f"- WARNING: {item}" for item in r["warnings"])
        lines.extend(f"- ERROR: {item}" for item in r["errors"])
        lines.append("")
    lines += ["## Interpretation", "",
              "- `USABLE`: IMU, GPS and camera video/PTS passed the basic checks.",
              "- `USABLE-SENSOR-ONLY`: IMU passed, but GPS and/or camera evidence is incomplete.",
              "- `NOT USABLE`: IMU is absent or failed basic checks.",
              "", "These are screening labels, not proof that a recording is suitable for model training. "
              "Thresholds should be reviewed against the actual dataset and project requirements.", ""]
    (output / "data_quality_summary.md").write_text("\n".join(lines), encoding="utf-8")


    # Additional Phase 1 deliverables specified in the project plan.
    report_lines = [
        "DATA QUALITY REPORT",
        f"Recordings inspected: {len(reports)}",
        f"USABLE: {counts['USABLE']}",
        f"USABLE-SENSOR-ONLY: {counts['USABLE-SENSOR-ONLY']}",
        f"NOT USABLE: {counts['NOT USABLE']}",
        "",
        "ISSUES BY RECORDING",
    ]
    for r in reports:
        report_lines.append(f"\n{r['run']} [{r['classification']}]")
        if not r["warnings"] and not r["errors"]:
            report_lines.append("  No issues flagged by automated checks.")
        report_lines.extend(f"  WARNING: {item}" for item in r["warnings"])
        report_lines.extend(f"  ERROR: {item}" for item in r["errors"])
    (output / "data_quality_report.txt").write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    usable_fields = ["ride_id", "path", "classification", "imu_rows", "imu_effective_hz",
                     "gps_valid_fix_pct", "camera_pts_frames", "camera_duration_s"]
    with (output / "usable_recordings.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=usable_fields)
        writer.writeheader()
        for r in reports:
            if r["classification"] not in ("USABLE", "USABLE-SENSOR-ONLY"):
                continue
            writer.writerow({
                "ride_id": r["run"], "path": r["path"], "classification": r["classification"],
                "imu_rows": r["imu"].get("rows", 0),
                "imu_effective_hz": (r["imu"].get("timestamps") or {}).get("effective_hz"),
                "gps_valid_fix_pct": (r["gps"].get("timestamps") or {}).get("valid_fix_pct"),
                "camera_pts_frames": r["camera"].get("pts_frames", 0),
                "camera_duration_s": (r["camera"].get("pts") or {}).get("duration_s"),
            })


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect two-wheeler recording data.")
    parser.add_argument("--runs", type=Path, required=True, help="Root directory containing recording folders")
    parser.add_argument("--output", type=Path, default=Path("ml_outputs/01_inspect"), help="Report output directory")
    parser.add_argument("--run", help="Inspect one recording by folder name")
    args = parser.parse_args()
    root = args.runs.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"Runs directory does not exist: {root}")
    run_dirs = discover_runs(root)
    if args.run:
        run_dirs = [p for p in run_dirs if p.name == args.run]
        if not run_dirs:
            parser.error(f"No recording named {args.run!r} found under {root}")
    if not run_dirs:
        parser.error(f"No recording folders found under {root}")
    reports = [inspect_run(path, root) for path in run_dirs]
    write_reports(reports, args.output.expanduser().resolve())
    print(f"Inspected {len(reports)} recording(s).")
    for label in ("USABLE", "USABLE-SENSOR-ONLY", "NOT USABLE"):
        print(f"  {label}: {sum(r['classification'] == label for r in reports)}")
    print(f"Reports written to: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
