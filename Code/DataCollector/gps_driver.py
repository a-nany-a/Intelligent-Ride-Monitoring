#!/usr/bin/env python3
"""Thread-Safe Asynchronous GPS / GNSS Driver for Multi-Sensor Fusion.

Reads serial NMEA streams in a dedicated background worker thread, parsing
RMC, GGA, GSA, and GSV sentences across all constellations (GPS, GLONASS,
Galileo, BeiDou). Exposes atomic snapshots of latest telemetry for high-rate
IMU loops, logging, and live inference without serial blocking or frame drops.
"""

import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

try:
    import serial
except ImportError:
    serial = None

try:
    import pynmea2
except ImportError:
    pynmea2 = None


def parse_nmea_coordinates(val_str: str, dir_str: str, is_longitude: bool = False) -> Optional[float]:
    """Convert NMEA format (DDMM.MMMMM or DDDMM.MMMMM) to decimal degrees."""
    if not val_str or not dir_str:
        return None
    try:
        val = float(val_str)
        split_idx = 3 if is_longitude else 2
        deg_part = float(val_str[:split_idx])
        min_part = float(val_str[split_idx:])
        decimal = deg_part + (min_part / 60.0)
        if dir_str.upper() in ("S", "W"):
            decimal = -decimal
        return decimal
    except (ValueError, IndexError):
        return None


def verify_nmea_checksum(sentence: str) -> bool:
    """Validate NMEA 0183 XOR checksum."""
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


class GpsDriver:
    def __init__(
        self,
        port: str = "/dev/serial0",
        baudrate: int = 9600,
        sentence_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        timeout: float = 1.0,
    ):
        self.port_name = port
        self.baudrate = baudrate
        self.sentence_callback = sentence_callback
        self.timeout = timeout

        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._ser: Optional[Any] = None

        # Thread-safe telemetry state
        self._state: Dict[str, Any] = {
            "status": "NO_FIX",
            "fix_quality_desc": "No Fix",
            "fix_quality": 0,
            "mode_fix": 1,
            "sats_tracked": 0,
            "sats_in_view": 0,
            "latitude": None,
            "longitude": None,
            "altitude_m": None,
            "speed_knots": 0.0,
            "speed_kmh": 0.0,
            "course_deg": 0.0,
            "hdop": None,
            "utc_time": "",
            "utc_date": "",
            "raw_sentence": "",
            "mono_ns": None,
            "sentences_count": 0,
        }

    def start(self):
        """Open serial port and launch background listener thread."""
        if self._running:
            return
        if serial is None:
            raise RuntimeError("Install pyserial: python3 -m pip install pyserial")

        self._ser = serial.Serial(self.port_name, baudrate=self.baudrate, timeout=self.timeout)
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="GpsDriverThread", daemon=True)
        self._thread.start()

    def stop(self):
        """Signal background thread and close serial connection."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._ser and hasattr(self._ser, "is_open") and self._ser.is_open:
            try:
                self._ser.close()
            except Exception:
                pass

    def _worker(self):
        """Continuous serial reader handling byte stream recovery and sentence parsing."""
        buffer = bytearray()

        while self._running:
            try:
                available = self._ser.in_waiting if self._ser else 0
                chunk = self._ser.read(available if available > 0 else 1)
                if not chunk:
                    continue

                buffer.extend(chunk)

                # Process complete newline-delimited lines
                while b"\n" in buffer:
                    raw_line, _, remaining = buffer.partition(b"\n")
                    buffer = bytearray(remaining)
                    arrival_ns = time.monotonic_ns()

                    line = raw_line.decode("ascii", errors="replace").strip()
                    if not line or not line.startswith("$"):
                        continue

                    self._parse_nmea_line(line, arrival_ns)

                # Prevent unbounded memory growth if serial port emits noise
                if len(buffer) > 4096:
                    buffer.clear()

            except Exception:
                if not self._running:
                    break
                time.sleep(0.1)

    def _parse_nmea_line(self, line: str, arrival_ns: int):
        """Parse NMEA sentence (using built-in parser or pynmea2) and update telemetry state."""
        if not verify_nmea_checksum(line):
            return

        body = line
        if "*" in body:
            body = body.split("*")[0]
        tokens = body.split(",")
        if not tokens or not tokens[0].startswith("$"):
            return

        header = tokens[0][1:]  # strip '$'
        sentence_type = header[2:] if len(header) >= 3 else header
        row_event = None

        with self._lock:
            self._state["sentences_count"] += 1
            self._state["raw_sentence"] = line

            # 1. RMC (Recommended Minimum Navigation Data)
            # $xxRMC,time,status,lat,N/S,lon,E/W,speed_kt,course_deg,date,mag_var,mag_dir,mode
            if sentence_type == "RMC" and len(tokens) >= 10:
                utc_time_raw = tokens[1]
                status_raw = tokens[2].upper()
                lat_raw, lat_dir = tokens[3], tokens[4]
                lon_raw, lon_dir = tokens[5], tokens[6]
                spd_raw = tokens[7]
                course_raw = tokens[8]
                date_raw = tokens[9]

                lat = parse_nmea_coordinates(lat_raw, lat_dir, is_longitude=False)
                lon = parse_nmea_coordinates(lon_raw, lon_dir, is_longitude=True)

                if status_raw == "A" and lat is not None and lon is not None:
                    self._state["status"] = "VALID"
                    self._state["latitude"] = lat
                    self._state["longitude"] = lon
                    self._state["mono_ns"] = arrival_ns
                else:
                    self._state["status"] = "NO_FIX"

                if spd_raw:
                    try:
                        spd_kt = float(spd_raw)
                        self._state["speed_knots"] = spd_kt
                        self._state["speed_kmh"] = spd_kt * 1.852
                    except ValueError:
                        pass

                if course_raw:
                    try:
                        self._state["course_deg"] = float(course_raw)
                    except ValueError:
                        pass

                if utc_time_raw:
                    self._state["utc_time"] = utc_time_raw
                if date_raw:
                    self._state["utc_date"] = date_raw

                row_event = dict(self._state)
                row_event["arrival_mono_ns"] = arrival_ns

            # 2. GGA (Global Positioning System Fix Data)
            # $xxGGA,time,lat,N/S,lon,E/W,qual,num_sats,hdop,alt,M,geosep,M,dgps_age,dgps_id
            elif sentence_type == "GGA" and len(tokens) >= 10:
                utc_time_raw = tokens[1]
                lat_raw, lat_dir = tokens[2], tokens[3]
                lon_raw, lon_dir = tokens[4], tokens[5]
                qual_raw = tokens[6]
                sats_raw = tokens[7]
                hdop_raw = tokens[8]
                alt_raw = tokens[9]

                qual = int(qual_raw) if qual_raw.isdigit() else 0
                self._state["fix_quality"] = qual

                if qual == 0:
                    self._state["status"] = "NO_FIX"
                    self._state["fix_quality_desc"] = "No Fix"
                elif qual == 1:
                    self._state["status"] = "VALID"
                    self._state["fix_quality_desc"] = "GPS SPS Fix"
                elif qual == 2:
                    self._state["status"] = "VALID"
                    self._state["fix_quality_desc"] = "DGPS Fix"
                elif qual >= 3:
                    self._state["status"] = "VALID"
                    self._state["fix_quality_desc"] = f"Enhanced Fix ({qual})"

                if sats_raw.isdigit():
                    self._state["sats_tracked"] = int(sats_raw)

                if hdop_raw:
                    try: self._state["hdop"] = float(hdop_raw)
                    except ValueError: pass

                if alt_raw:
                    try: self._state["altitude_m"] = float(alt_raw)
                    except ValueError: pass

                if qual > 0:
                    lat = parse_nmea_coordinates(lat_raw, lat_dir, is_longitude=False)
                    lon = parse_nmea_coordinates(lon_raw, lon_dir, is_longitude=True)
                    if lat is not None and lon is not None:
                        self._state["latitude"] = lat
                        self._state["longitude"] = lon
                        self._state["mono_ns"] = arrival_ns

                if utc_time_raw:
                    self._state["utc_time"] = utc_time_raw

            # 3. GSA (DOP and Active Satellites)
            # $xxGSA,mode1,mode2,sv1..sv12,pdop,hdop,vdop
            elif sentence_type == "GSA" and len(tokens) >= 18:
                mode2_raw = tokens[2]
                hdop_raw = tokens[16]
                if mode2_raw.isdigit():
                    self._state["mode_fix"] = int(mode2_raw)
                if hdop_raw:
                    try: self._state["hdop"] = float(hdop_raw)
                    except ValueError: pass

            # 4. GSV (Satellites in View)
            # $xxGSV,total_msgs,msg_num,total_sats,prn1,elev1,azim1,snr1...
            elif sentence_type == "GSV" and len(tokens) >= 4:
                total_sats_raw = tokens[3]
                if total_sats_raw.isdigit():
                    self._state["sats_in_view"] = int(total_sats_raw)

        if row_event and self.sentence_callback:
            try:
                self.sentence_callback(row_event)
            except Exception:
                pass

    def snapshot(self, now_mono_ns: Optional[int] = None) -> Dict[str, Any]:
        """Return a thread-safe snapshot of latest GPS telemetry."""
        if now_mono_ns is None:
            now_mono_ns = time.monotonic_ns()

        with self._lock:
            snap = dict(self._state)

        fix_ns = snap["mono_ns"]
        snap["fix_age_ms"] = "" if fix_ns is None else (now_mono_ns - fix_ns) / 1_000_000.0
        return snap

    def wait_for_fix(self, timeout_sec: float = 60.0, print_progress: bool = True) -> bool:
        """Wait for a valid 2D/3D fix while providing live satellite progress feedback."""
        if timeout_sec <= 0:
            return True

        deadline = time.monotonic() + timeout_sec
        last_print = 0.0

        if print_progress:
            print(f"[*] Waiting up to {timeout_sec:g}s for valid GPS fix outdoors...")

        while time.monotonic() < deadline:
            snap = self.snapshot()
            if snap["status"] == "VALID" and snap["latitude"] is not None:
                if print_progress:
                    print(f"    [+] GPS Fix Acquired! Lat: {snap['latitude']:.5f}, Lon: {snap['longitude']:.5f} (Sats: {snap['sats_tracked']})")
                return True

            if print_progress and time.monotonic() - last_print >= 2.0:
                remaining = int(deadline - time.monotonic())
                sats = snap['sats_tracked']
                in_view = snap['sats_in_view']
                print(f"    [...] Searching satellites... ({remaining}s remaining | Tracked: {sats} | In view: {in_view})")
                last_print = time.monotonic()

            time.sleep(0.1)

        return False
