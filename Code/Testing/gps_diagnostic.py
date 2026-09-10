#!/usr/bin/env python3
"""Interactive GPS / GNSS Diagnostics & Satellite Signal Monitor.

Provides deep hardware and protocol visibility:
1. Detects serial ports and auto-probes baud rates.
2. Decodes all NMEA sentence types (RMC, GGA, GSA, GSV) across all constellations
   (GPS, GLONASS, Galileo, BeiDou).
3. Displays live satellite SNR (Signal-to-Noise Ratio) bars, tracked satellites,
   HDOP precision, fix status (2D/3D), altitude, speed, coordinates, and raw NMEA stream.
4. Detects Raspberry Pi OS serial-getty / console conflicts.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Add DataCollector path to import configure_ublox
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "DataCollector"))
try:
    from gps_driver import configure_ublox
except ImportError:
    configure_ublox = None

try:
    import serial
except ImportError:
    serial = None

try:
    import pynmea2
except ImportError:
    pynmea2 = None

COMMON_PORTS = ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0", "/dev/ttyUSB0", "/dev/ttyACM0"]
COMMON_BAUDS = [9600, 115200, 38400, 19200, 4800, 57600]


def check_system_environment():
    warnings = []
    # Check dialout group
    try:
        import grp
        groups = [grp.getgrgid(g).gr_name for g in os.getgroups()]
        if "dialout" not in groups and os.geteuid() != 0:
            warnings.append("Current user is not in 'dialout' group. Serial access might fail. Run: sudo usermod -a -G dialout $USER")
    except Exception:
        pass

    # Check for active serial-getty service
    for s in ["serial-getty@ttyAMA0.service", "serial-getty@ttyS0.service", "serial-getty@serial0.service"]:
        try:
            res = subprocess.run(["systemctl", "is-active", s], capture_output=True, text=True)
            if res.stdout.strip() == "active":
                warnings.append(f"{s} is ACTIVE! It intercepts UART bytes and corrupts NMEA sentences. Run: sudo bash Code/Testing/setup_serial.sh")
        except Exception:
            pass

    return warnings


def find_serial_ports():
    found = []
    for p in COMMON_PORTS:
        if os.path.exists(p):
            found.append(p)
    for p in sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")):
        if p not in found:
            found.append(p)
    return found


def probe_baudrate(port):
    """Scan common baud rates to find one emitting valid NMEA sentences."""
    if serial is None:
        return 9600
    print(f"[*] Auto-detecting baud rate on {port}...")
    for baud in COMMON_BAUDS:
        try:
            with serial.Serial(port, baudrate=baud, timeout=1.2) as ser:
                ser.reset_input_buffer()
                start = time.time()
                while time.time() - start < 1.5:
                    line = ser.readline().decode("ascii", errors="ignore").strip()
                    if line.startswith("$") and "*" in line:
                        print(f"    [+] Found valid NMEA stream at {baud} baud! (Sample: {line[:30]}...)")
                        return baud
        except (serial.SerialException, OSError):
            continue
    return None


def get_signal_bar(snr, max_snr=50, width=10):
    """Render an ASCII bar for satellite SNR (in dB-Hz)."""
    if snr is None or snr == "" or snr == 0:
        return "[" + "░" * width + "] ( 0 dB)"
    try:
        val = int(snr)
    except ValueError:
        return "[" + "░" * width + "] ( 0 dB)"
    filled = max(0, min(width, int(round((val / max_snr) * width))))
    empty = width - filled
    return f"[{'█' * filled}{'░' * empty}] ({val:2d} dB)"


def parse_nmea_coordinates(val_str: str, dir_str: str, is_longitude: bool = False):
    if not val_str or not dir_str:
        return None
    try:
        split_idx = 3 if is_longitude else 2
        deg_part = float(val_str[:split_idx])
        min_part = float(val_str[split_idx:])
        decimal = deg_part + (min_part / 60.0)
        if dir_str.upper() in ("S", "W"):
            decimal = -decimal
        return decimal
    except Exception:
        return None


def verify_nmea_checksum(sentence: str) -> bool:
    if "*" not in sentence:
        return True
    try:
        payload, cs = sentence.rsplit("*", 1)
        if payload.startswith("$"):
            payload = payload[1:]
        expected = int(cs[:2], 16)
        actual = 0
        for ch in payload:
            actual ^= ord(ch)
        return actual == expected
    except Exception:
        return False


class GpsTelemetry:
    def __init__(self):
        self.status = "NO FIX"
        self.fix_type_desc = "No Fix"
        self.fix_quality_raw = 0
        self.mode_fix = 1
        self.latitude = None
        self.longitude = None
        self.altitude_m = None
        self.speed_kmh = 0.0
        self.speed_knots = 0.0
        self.course_deg = 0.0
        self.hdop = None
        self.pdop = None
        self.vdop = None
        self.utc_time = None
        self.utc_date = None
        self.sats_tracked = 0
        self.sats_in_view = 0
        self.satellites_info = {}
        self.active_prns = set()
        self.sentences_received = 0
        self.checksum_errors = 0
        self.last_update_mono = 0.0
        self.last_sentences = []

    def update_sentence(self, line: str):
        self.sentences_received += 1
        if len(self.last_sentences) >= 6:
            self.last_sentences.pop(0)
        self.last_sentences.append(line)

        if not verify_nmea_checksum(line):
            self.checksum_errors += 1
            return

        body = line.split("*")[0] if "*" in line else line
        tokens = body.split(",")
        if not tokens or not tokens[0].startswith("$"):
            return

        header = tokens[0][1:]
        sentence_type = header[2:] if len(header) >= 3 else header
        self.last_update_mono = time.monotonic()

        # 1. RMC
        if sentence_type == "RMC" and len(tokens) >= 10:
            utc_time, status, lat_raw, lat_dir, lon_raw, lon_dir, spd_raw, crs_raw, date_raw = tokens[1:10]
            lat = parse_nmea_coordinates(lat_raw, lat_dir, False)
            lon = parse_nmea_coordinates(lon_raw, lon_dir, True)

            if status.upper() == "A" and lat is not None and lon is not None:
                self.status = "VALID"
                self.latitude = lat
                self.longitude = lon
                if spd_raw:
                    try:
                        spd_kt = float(spd_raw)
                        self.speed_knots = spd_kt
                        self.speed_kmh = spd_kt * 1.852
                    except ValueError:
                        pass
                else:
                    self.speed_knots = 0.0
                    self.speed_kmh = 0.0

                if crs_raw:
                    try: self.course_deg = float(crs_raw)
                    except ValueError: pass
                else:
                    self.course_deg = 0.0
            else:
                self.status = "NO FIX"
                self.speed_knots = 0.0
                self.speed_kmh = 0.0
                self.course_deg = 0.0

            if utc_time: self.utc_time = utc_time
            if date_raw: self.utc_date = date_raw

        # 2. GGA
        elif sentence_type == "GGA" and len(tokens) >= 10:
            utc_time, lat_raw, lat_dir, lon_raw, lon_dir, qual_raw, sats_raw, hdop_raw, alt_raw = tokens[1:10]
            qual = int(qual_raw) if qual_raw.isdigit() else 0
            self.fix_quality_raw = qual

            if qual == 0:
                self.status = "NO FIX"
                self.fix_type_desc = "Invalid / No Fix"
                self.altitude_m = None
            elif qual == 1:
                self.status = "VALID"
                self.fix_type_desc = "3D/2D GPS SPS Fix"
            elif qual == 2:
                self.status = "VALID"
                self.fix_type_desc = "DGPS Fix"
            elif qual >= 3:
                self.status = "VALID"
                self.fix_type_desc = f"Enhanced Fix ({qual})"

            if sats_raw.isdigit():
                self.sats_tracked = int(sats_raw)
            if hdop_raw:
                try: self.hdop = float(hdop_raw)
                except ValueError: pass
            if alt_raw:
                try: self.altitude_m = float(alt_raw)
                except ValueError: pass

            if qual > 0:
                lat = parse_nmea_coordinates(lat_raw, lat_dir, False)
                lon = parse_nmea_coordinates(lon_raw, lon_dir, True)
                if lat is not None and lon is not None:
                    self.latitude = lat
                    self.longitude = lon

            if utc_time: self.utc_time = utc_time

        # 3. GSA
        elif sentence_type == "GSA" and len(tokens) >= 18:
            mode_fix = int(tokens[2]) if tokens[2].isdigit() else 1
            self.mode_fix = mode_fix
            if mode_fix == 1: self.fix_type_desc = "No Fix (1D)"
            elif mode_fix == 2: self.fix_type_desc = "2D Fix"
            elif mode_fix == 3: self.fix_type_desc = "3D Fix"

            active = set()
            for idx in range(3, 15):
                prn = tokens[idx].strip()
                if prn.isdigit():
                    active.add(int(prn))
            if active:
                self.active_prns = active

            try: self.pdop = float(tokens[15])
            except ValueError: pass
            try: self.hdop = float(tokens[16])
            except ValueError: pass
            try: self.vdop = float(tokens[17])
            except ValueError: pass

        # 4. GSV
        elif sentence_type == "GSV" and len(tokens) >= 4:
            if tokens[3].isdigit():
                self.sats_in_view = int(tokens[3])

            for idx in range(4, len(tokens) - 3, 4):
                prn_raw = tokens[idx].strip()
                elev_raw = tokens[idx + 1].strip() if idx + 1 < len(tokens) else ""
                azim_raw = tokens[idx + 2].strip() if idx + 2 < len(tokens) else ""
                snr_raw = tokens[idx + 3].strip() if idx + 3 < len(tokens) else ""
                if prn_raw.isdigit():
                    p = int(prn_raw)
                    snr = int(snr_raw) if snr_raw.isdigit() else 0
                    self.satellites_info[p] = {"snr": snr, "elev": elev_raw or "--", "azim": azim_raw or "--"}


def render_dashboard(telem, port, baud, warnings):
    os.system("clear")
    term_width = shutil.get_terminal_size((80, 24)).columns

    print("=" * min(term_width, 80))
    print(f" GPS / GNSS Hardware Diagnostics & Real-Time Monitor [{port} @ {baud} baud]")
    print("=" * min(term_width, 80))

    if warnings:
        print("\n [!] SYSTEM CONFIGURATION WARNINGS:")
        for w in warnings:
            print(f"   * {w}")
        print()

    status_color = "\033[92m" if telem.status == "VALID" else "\033[93m"
    reset_color = "\033[0m"
    print(f" Fix Status   : {status_color}▶ {telem.status} ({telem.fix_type_desc}){reset_color}")
    print(f" Satellites   : Tracked in fix: {telem.sats_tracked} | Total visible: {telem.sats_in_view} (Active PRNs: {len(telem.active_prns)})")
    
    if telem.latitude is not None and telem.longitude is not None:
        print(f" Coordinates  : Lat: {telem.latitude:.6f}° | Lon: {telem.longitude:.6f}° | Alt: {telem.altitude_m if telem.altitude_m is not None else '--'} m")
    else:
        print(f" Coordinates  : Lat: Searching... | Lon: Searching... | Alt: --")

    print(f" Dynamics     : Speed: {telem.speed_kmh:.1f} km/h ({telem.speed_knots:.1f} kt) | Heading: {telem.course_deg:.1f}°")
    print(f" Precision    : HDOP: {telem.hdop if telem.hdop is not None else '--'} | PDOP: {telem.pdop if telem.pdop is not None else '--'} | VDOP: {telem.vdop if telem.vdop is not None else '--'}")
    print(f" UTC Time/Date: {telem.utc_date or '--'} {telem.utc_time or '--'} | Packets: {telem.sentences_received} (Errors: {telem.checksum_errors})")

    print("\n Satellite Signal Strengths (SNR / CNo in dB-Hz):")
    if telem.satellites_info:
        sorted_prns = sorted(telem.satellites_info.keys())
        col1 = sorted_prns[:8]
        col2 = sorted_prns[8:16]
        for idx in range(max(len(col1), len(col2))):
            line_str = " "
            if idx < len(col1):
                p = col1[idx]
                info = telem.satellites_info[p]
                act_tag = "*" if p in telem.active_prns else " "
                bar = get_signal_bar(info['snr'])
                line_str += f"{act_tag}PRN {p:02d}: {bar}  "
            if idx < len(col2):
                p = col2[idx]
                info = telem.satellites_info[p]
                act_tag = "*" if p in telem.active_prns else " "
                bar = get_signal_bar(info['snr'])
                line_str += f"{act_tag}PRN {p:02d}: {bar}"
            print(line_str)
        print("   (* = used in active position fix)")
    else:
        print("   [i] Waiting for GSV sentences from GPS receiver...")

    if telem.status != "VALID":
        print("\n [?] NO FIX TROUBLESHOOTING CHECKLIST:")
        if telem.sats_in_view == 0 and telem.sentences_received > 10:
            print("   1. Zero satellites in view: Is the antenna outdoors with a clear view of the sky?")
            print("   2. Patch antenna orientation: Is the ceramic patch facing UP toward the sky?")
            print("   3. Power supply: If using NEO-6M, ensure VCC is connected to Pi 5V (Pin 2/4) not 3.3V.")
        elif telem.sats_in_view > 0 and telem.sats_tracked < 4:
            print(f"   * Seeing {telem.sats_in_view} satellites, acquiring ephemeris data. Keep device still outdoors (1-3 min).")
        print("   * Watch the onboard PPS LED: When it starts blinking 1 Hz, 3D fix is locked.")

    print("\n Recent Raw NMEA Sentences:")
    for s in telem.last_sentences[-3:]:
        print(f"   > {s[:74]}")

    print("\n" + "=" * min(term_width, 80))
    print(" Press Ctrl+C to exit diagnostic monitor.")


def main():
    parser = argparse.ArgumentParser(description="GPS Hardware Diagnostic & Live Satellite Monitor")
    parser.add_argument("--port", type=str, default=None, help="Serial port (default: auto-detect)")
    parser.add_argument("--baud", type=int, default=None, help="Baud rate (default: auto-detect)")
    parser.add_argument("--raw", action="store_true", help="Print raw NMEA sentences directly without dashboard")
    args = parser.parse_args()

    warnings = check_system_environment()

    if serial is None:
        print("[!] pyserial is not installed. Please install: python3 -m pip install pyserial")
        sys.exit(1)

    port = args.port
    if not port:
        ports = find_serial_ports()
        if not ports:
            print("[!] No serial ports found. Ensure UART is enabled in config.txt and reboot.")
            sys.exit(1)
        port = ports[0]
        print(f"[*] Available serial ports: {ports}. Using default: {port}")

    baud = args.baud
    if not baud:
        baud = probe_baudrate(port)
        if not baud:
            print(f"[!] Could not auto-detect baud rate on {port}. Falling back to 9600.")
            baud = 9600

    try:
        ser = serial.Serial(port, baudrate=baud, timeout=1.0)
    except Exception as e:
        print(f"[!] Error opening {port}: {e}")
        if "Permission denied" in str(e):
            print("    Run: sudo usermod -a -G dialout $USER and reboot, or run with sudo.")
        sys.exit(1)

    telem = GpsTelemetry()
    last_render = 0.0

    print(f"[*] Connected to {port} at {baud} baud.")
    if configure_ublox:
        print("[*] Sending UBX-CFG-NAV5 to configure NEO-6M for Automotive Dynamic Model...")
        if configure_ublox(ser, dynamic_model="automotive", rate_hz=1):
            print("    [+] Successfully applied Automotive Dynamic Model to u-blox GPS!")
        else:
            print("    [!] Note: UBX config skipped or not acknowledged (operating in default mode).")

    print("[*] Reading NMEA sentences...")

    try:
        while True:
            raw_bytes = ser.readline()
            if not raw_bytes:
                continue
            line = raw_bytes.decode("ascii", errors="replace").strip()
            if not line.startswith("$"):
                continue

            if args.raw:
                print(f"[{time.strftime('%H:%M:%S')}] {line}")
                continue

            telem.update_sentence(line)
            now = time.monotonic()
            if now - last_render >= 0.4:
                render_dashboard(telem, port, baud, warnings)
                last_render = now

    except KeyboardInterrupt:
        print("\n[*] Diagnostic stopped.")
    finally:
        ser.close()


if __name__ == "__main__":
    main()
