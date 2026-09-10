#!/usr/bin/env python3
"""GPS Run Trajectory & Accuracy Analyzer.

Analyzes GPS accuracy from recorded runs (e.g. straight line walking and turning):
- Total distance traveled and duration
- Average and peak walking speed (km/h)
- Turning angle and heading changes
- Segment linearity and GPS drift (HDOP)
- ASCII path visualization
"""

import csv
import math
import sys
from pathlib import Path


def haversine(lat1, lon1, lat2, lon2):
    """Distance in meters between two lat/lon points."""
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * R * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def calculate_bearing(lat1, lon1, lat2, lon2):
    """Initial compass bearing in degrees from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.cos(phi1) * math.cos(phi2) * math.cos(dlambda)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def compass_heading_name(bearing_deg):
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    idx = int((bearing_deg + 22.5) // 45) % 8
    return names[idx]


def analyze_run(run_path: Path):
    if run_path.is_file() and run_path.name.endswith(".csv"):
        gps_csv = run_path
    else:
        gps_csv = run_path / "gps.csv"
        if not gps_csv.exists():
            matches = list(Path("runs").glob(f"*{run_path.name}*"))
            if matches and (matches[0] / "gps.csv").exists():
                gps_csv = matches[0] / "gps.csv"
            else:
                print(f"[!] Could not find gps.csv in {run_path}")
                sys.exit(1)

    print("=" * 65)
    print(f" GPS Trajectory & Accuracy Analysis: {gps_csv.parent.name}")
    print("=" * 65)

    rows = []
    with gps_csv.open("r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)

    if not rows:
        print("[!] gps.csv is empty.")
        return

    valid_points = []
    no_fix_count = 0

    for r in rows:
        status = r.get("status", "").upper()
        lat_str = r.get("latitude", "").strip()
        lon_str = r.get("longitude", "").strip()
        speed_str = r.get("speed_kmh", "0").strip()
        hdop_str = r.get("hdop", "").strip()
        sats_str = r.get("sats_tracked", "0").strip()
        time_str = r.get("nmea_time_utc", "").strip() or r.get("arrival_utc_time", "")

        if status == "VALID" and lat_str and lon_str:
            try:
                lat = float(lat_str)
                lon = float(lon_str)
                spd = float(speed_str) if speed_str else 0.0
                hdop = float(hdop_str) if hdop_str else 99.99
                sats = int(sats_str) if sats_str.isdigit() else 0
                valid_points.append({
                    "time": time_str,
                    "lat": lat,
                    "lon": lon,
                    "speed_kmh": spd,
                    "hdop": hdop,
                    "sats": sats,
                })
            except ValueError:
                no_fix_count += 1
        else:
            no_fix_count += 1

    total_points = len(rows)
    valid_count = len(valid_points)
    print(f"\n[1] Fix Reliability:")
    print(f"    - Total NMEA Sentences: {total_points}")
    print(f"    - Valid 3D Fix Points : {valid_count} ({valid_count/total_points*100:.1f}%)")
    print(f"    - Lost / No-Fix Points: {no_fix_count}")

    if valid_count < 2:
        print("\n[!] Not enough valid GPS fix points to calculate motion trajectory.")
        return

    # Accuracy Metrics
    hdops = [p["hdop"] for p in valid_points if p["hdop"] < 90.0]
    avg_hdop = sum(hdops) / len(hdops) if hdops else 99.99
    best_hdop = min(hdops) if hdops else 99.99
    sats = [p["sats"] for p in valid_points]
    avg_sats = sum(sats) / len(sats) if sats else 0

    print(f"\n[2] Signal Precision (HDOP):")
    print(f"    - Average Satellites Tracked: {avg_sats:.1f}")
    print(f"    - Best HDOP Precision       : {best_hdop:.2f} (lower is better, < 2.0 is ideal)")
    print(f"    - Average HDOP Precision    : {avg_hdop:.2f}")

    # Distance and Kinematics
    total_dist_m = 0.0
    step_distances = []
    step_bearings = []

    for i in range(1, len(valid_points)):
        p1 = valid_points[i - 1]
        p2 = valid_points[i]
        d = haversine(p1["lat"], p1["lon"], p2["lat"], p2["lon"])
        b = calculate_bearing(p1["lat"], p1["lon"], p2["lat"], p2["lon"])
        total_dist_m += d
        step_distances.append(d)
        if d > 0.4:  # Only measure bearing if actually displaced > 40cm
            step_bearings.append((i, b, d))

    speeds = [p["speed_kmh"] for p in valid_points if p["speed_kmh"] > 0.5]
    avg_speed = sum(speeds) / len(speeds) if speeds else 0.0
    peak_speed = max([p["speed_kmh"] for p in valid_points]) if valid_points else 0.0

    print(f"\n[3] Motion & Distance:")
    print(f"    - Start Coordinates : {valid_points[0]['lat']:.6f}, {valid_points[0]['lon']:.6f}")
    print(f"    - End Coordinates   : {valid_points[-1]['lat']:.6f}, {valid_points[-1]['lon']:.6f}")
    print(f"    - Cumulative Path   : {total_dist_m:.1f} meters")
    print(f"    - Average Walk Speed: {avg_speed:.2f} km/h (~{avg_speed/3.6:.2f} m/s - typical human walk)")
    print(f"    - Peak Speed        : {peak_speed:.2f} km/h")

    # Detect Straight Line -> Turn -> Straight Line
    print(f"\n[4] Trajectory & Turn Detection (Straight Line -> Turn -> Straight):")
    if len(step_bearings) >= 4:
        first_quarter = step_bearings[:max(2, len(step_bearings) // 3)]
        last_quarter = step_bearings[-max(2, len(step_bearings) // 3):]

        avg_initial_heading = sum(b for _, b, _ in first_quarter) / len(first_quarter)
        avg_final_heading = sum(b for _, b, _ in last_quarter) / len(last_quarter)
        turn_angle = abs(avg_final_heading - avg_initial_heading)
        if turn_angle > 180:
            turn_angle = 360 - turn_angle

        print(f"    - Initial Leg Heading : {avg_initial_heading:.1f}° ({compass_heading_name(avg_initial_heading)})")
        print(f"    - Final Leg Heading   : {avg_final_heading:.1f}° ({compass_heading_name(avg_final_heading)})")
        print(f"    - Detected Turn Angle : {turn_angle:.1f}° change")

        if turn_angle >= 35.0:
            print(f"    [+] CONFIRMED: Distinct turn of {turn_angle:.1f}° successfully detected by GPS!")
        else:
            print(f"    [i] Minor heading drift ({turn_angle:.1f}°). Path was mostly uniform direction.")
    else:
        print("    [i] Walk displacement was under 5 meters; insufficient points to separate legs.")

    print("\n" + "=" * 65)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        runs = sorted(Path("runs").glob("run_*"))
        if runs:
            target = runs[-1]
            print(f"No path specified. Analyzing most recent run: {target}")
            analyze_run(target)
        else:
            print("Usage: python3 Code/Testing/analyze_gps_run.py <runs/run_directory_or_gps.csv>")
            sys.exit(1)
    else:
        analyze_run(Path(sys.argv[1]))
