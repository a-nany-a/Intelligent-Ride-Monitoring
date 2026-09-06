#!/usr/bin/env python3
"""GPS Logger & Live NMEA Telemetry Streamer."""

import csv
import sys
import time

try:
    import pynmea2
    import serial
except ImportError:
    print("Please install required libraries: python3 -m pip install pyserial pynmea2")
    sys.exit(1)

GPS_PORT = "/dev/serial0"
GPS_BAUD = 9600

print(f"Connecting to GPS on {GPS_PORT} at {GPS_BAUD} baud...")
try:
    gps = serial.Serial(GPS_PORT, GPS_BAUD, timeout=1)
except Exception as e:
    print(f"[!] Failed to open serial port {GPS_PORT}: {e}")
    print("    Check wiring and run: sudo bash Code/Testing/setup_serial.sh")
    sys.exit(1)

output_file = "gps_data.csv"
print(f"Logging GPS data to '{output_file}'. Press Ctrl+C to stop.\n")

latest_telemetry = {
    "status": "NO FIX",
    "latitude": "",
    "longitude": "",
    "altitude_m": "",
    "speed_knots": 0.0,
    "speed_kmh": 0.0,
    "course_deg": 0.0,
    "sats_tracked": 0,
    "sats_in_view": 0,
    "hdop": "",
}

with open(output_file, "w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow([
        "timestamp_unix",
        "utc_time",
        "latitude",
        "longitude",
        "altitude_m",
        "speed_kmh",
        "speed_knots",
        "course_deg",
        "sats_tracked",
        "hdop",
        "fix_status",
        "raw_sentence",
    ])

    last_print = 0.0

    try:
        while True:
            raw_bytes = gps.readline()
            if not raw_bytes:
                continue

            line = raw_bytes.decode("ascii", errors="replace").strip()
            if not line.startswith("$"):
                continue

            try:
                msg = pynmea2.parse(line, check=True)
            except Exception:
                continue

            stype = getattr(msg, "sentence_type", None) or line[3:6]
            timestamp = time.time()
            updated = False

            if stype == "RMC":
                if getattr(msg, "status", None) == "A":
                    latest_telemetry["status"] = "VALID"
                    try:
                        latest_telemetry["latitude"] = msg.latitude
                        latest_telemetry["longitude"] = msg.longitude
                    except Exception:
                        pass
                else:
                    latest_telemetry["status"] = "NO FIX"

                if getattr(msg, "spd_over_grnd", None) is not None:
                    try:
                        spd_kt = float(msg.spd_over_grnd or 0.0)
                        latest_telemetry["speed_knots"] = spd_kt
                        latest_telemetry["speed_kmh"] = spd_kt * 1.852
                    except ValueError:
                        pass

                if getattr(msg, "true_course", None) is not None:
                    try:
                        latest_telemetry["course_deg"] = float(msg.true_course or 0.0)
                    except ValueError:
                        pass

                updated = True

            elif stype == "GGA":
                qual = int(getattr(msg, "gps_qual", 0) or 0)
                if qual > 0:
                    latest_telemetry["status"] = "VALID"
                    try:
                        latest_telemetry["latitude"] = msg.latitude
                        latest_telemetry["longitude"] = msg.longitude
                    except Exception:
                        pass
                else:
                    latest_telemetry["status"] = "NO FIX"

                if getattr(msg, "num_sats", None):
                    try: latest_telemetry["sats_tracked"] = int(msg.num_sats)
                    except ValueError: pass

                if getattr(msg, "altitude", None):
                    try: latest_telemetry["altitude_m"] = float(msg.altitude)
                    except ValueError: pass

                if getattr(msg, "horizontal_dil", None):
                    try: latest_telemetry["hdop"] = float(msg.horizontal_dil)
                    except ValueError: pass

                updated = True

            elif stype == "GSV":
                if getattr(msg, "num_sv_in_view", None):
                    try: latest_telemetry["sats_in_view"] = int(msg.num_sv_in_view)
                    except ValueError: pass

            if updated:
                utc_time_str = str(getattr(msg, "timestamp", ""))
                writer.writerow([
                    timestamp,
                    utc_time_str,
                    latest_telemetry["latitude"],
                    latest_telemetry["longitude"],
                    latest_telemetry["altitude_m"],
                    f"{latest_telemetry['speed_kmh']:.2f}",
                    f"{latest_telemetry['speed_knots']:.2f}",
                    f"{latest_telemetry['course_deg']:.1f}",
                    latest_telemetry["sats_tracked"],
                    latest_telemetry["hdop"],
                    latest_telemetry["status"],
                    line,
                ])
                file.flush()

            if time.time() - last_print >= 0.5:
                lat_disp = f"{latest_telemetry['latitude']:.5f}" if isinstance(latest_telemetry['latitude'], float) else "--"
                lon_disp = f"{latest_telemetry['longitude']:.5f}" if isinstance(latest_telemetry['longitude'], float) else "--"
                print(
                    f"Status: {latest_telemetry['status']:7s} | "
                    f"Sats Tracked: {latest_telemetry['sats_tracked']:2d} (In view: {latest_telemetry['sats_in_view']:2d}) | "
                    f"Lat: {lat_disp:9s} | Lon: {lon_disp:9s} | "
                    f"Speed: {latest_telemetry['speed_kmh']:5.1f} km/h | "
                    f"HDOP: {str(latest_telemetry['hdop']):4s}"
                )
                last_print = time.time()

    except KeyboardInterrupt:
        print("\n[*] GPS logging stopped.")
    finally:
        gps.close()
