#!/usr/bin/env python3
"""Raspberry Pi health logger: CPU temperature, clock, and firmware throttle / under-voltage flags.

Runs in a background thread once per second so the IMU loop never waits on sysfs or vcgencmd.
Every sample is written to health.csv and fsync'd, and the other open data files are fsync'd
too, so if the Pi loses power mid-run the last second before the cut-off is still on the SD card
(without fsync Linux can hold up to ~30 s of written data in RAM, which is lost on power loss).

Throttle flags (vcgencmd get_throttled):
  bit 0  under-voltage now          bit 16 under-voltage has occurred since boot
  bit 1  ARM frequency capped now   bit 17 frequency capping has occurred
  bit 2  throttled now              bit 18 throttling has occurred
  bit 3  soft temperature limit now bit 19 soft temperature limit has occurred
"""

import csv
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

THERMAL_PATH = Path("/sys/class/thermal/thermal_zone0/temp")
CPU_FREQ_PATH = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
THROTTLED_SYSFS_PATH = Path("/sys/devices/platform/soc/soc:firmware/get_throttled")

UNDERVOLTAGE_NOW, FREQ_CAPPED_NOW, THROTTLED_NOW, SOFT_TEMP_LIMIT_NOW = 0x1, 0x2, 0x4, 0x8
UNDERVOLTAGE_OCCURRED, FREQ_CAPPED_OCCURRED, THROTTLED_OCCURRED, SOFT_TEMP_LIMIT_OCCURRED = (
    0x10000, 0x20000, 0x40000, 0x80000)
HOT_CPU_TEMP_C = 80.0  # firmware starts throttling at 80-85 C


def read_cpu_temp_c() -> Optional[float]:
    try:
        return int(THERMAL_PATH.read_text().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def read_cpu_freq_mhz() -> Optional[float]:
    try:
        return int(CPU_FREQ_PATH.read_text().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def read_throttled() -> Optional[int]:
    """Firmware throttle bitmask from sysfs, falling back to vcgencmd."""
    try:
        return int(THROTTLED_SYSFS_PATH.read_text().strip(), 16)
    except (OSError, ValueError):
        pass
    binary = shutil.which("vcgencmd")
    if binary is None:
        return None
    try:
        out = subprocess.run([binary, "get_throttled"], capture_output=True, text=True, timeout=2).stdout
        return int(out.strip().split("=", 1)[1], 16)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def describe_throttled(flags: Optional[int]) -> str:
    """Short human-readable summary of a throttle bitmask."""
    if flags is None:
        return "unknown"
    now = [name for bit, name in ((UNDERVOLTAGE_NOW, "UNDER-VOLTAGE"), (THROTTLED_NOW, "THROTTLED"),
                                  (FREQ_CAPPED_NOW, "FREQ-CAPPED"), (SOFT_TEMP_LIMIT_NOW, "SOFT-TEMP-LIMIT"))
           if flags & bit]
    past = [name for bit, name in ((UNDERVOLTAGE_OCCURRED, "under-voltage"), (THROTTLED_OCCURRED, "throttling"),
                                   (FREQ_CAPPED_OCCURRED, "freq-capping"), (SOFT_TEMP_LIMIT_OCCURRED, "soft-temp-limit"))
            if flags & bit]
    if not now and not past:
        return "OK"
    parts = []
    if now:
        parts.append("NOW: " + ", ".join(now))
    if past:
        parts.append("since boot: " + ", ".join(past))
    return " | ".join(parts)


def describe_run_flags(seen: int) -> str:
    """Summary of the throttle states actually observed while sampling (the 'now' bits OR'd together)."""
    during = [name for bit, name in ((UNDERVOLTAGE_NOW, "UNDER-VOLTAGE"), (THROTTLED_NOW, "THROTTLED"),
                                     (FREQ_CAPPED_NOW, "FREQ-CAPPED"), (SOFT_TEMP_LIMIT_NOW, "SOFT-TEMP-LIMIT"))
              if seen & bit]
    return "during run: " + (", ".join(during) if during else "no under-voltage or throttling")


class HealthMonitor:
    """Background 1 Hz sampler writing health.csv; latest values are readable lock-free."""

    def __init__(self, csv_path: Path, origin_ns: Optional[int] = None, period_s: float = 1.0):
        self.csv_path = Path(csv_path)
        self.origin_ns = origin_ns
        self.period_s = period_s
        self.cpu_temp_c: Optional[float] = None
        self.cpu_freq_mhz: Optional[float] = None
        self.throttled: Optional[int] = None
        self.max_cpu_temp_c: Optional[float] = None
        self.throttled_seen = 0  # OR of every bitmask seen during the run
        self._sync_fds: List[int] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._file = None
        self._writer = None

    def sample(self) -> None:
        """Take one reading now (also called once before the thread starts so values exist immediately)."""
        self.cpu_temp_c = read_cpu_temp_c()
        self.cpu_freq_mhz = read_cpu_freq_mhz()
        self.throttled = read_throttled()
        if self.cpu_temp_c is not None:
            self.max_cpu_temp_c = max(self.max_cpu_temp_c or self.cpu_temp_c, self.cpu_temp_c)
        if self.throttled is not None:
            self.throttled_seen |= self.throttled

    def add_sync_file(self, file_obj) -> None:
        """fsync this file's descriptor every period (the owning thread still does the flush())."""
        self._sync_fds.append(file_obj.fileno())

    def start(self) -> None:
        self._file = self.csv_path.open("w", newline="")
        self._writer = csv.writer(self._file)
        self._writer.writerow(["mono_ns", "elapsed_ns", "utc_time", "cpu_temp_c", "cpu_freq_mhz",
                               "throttled_hex", "under_voltage_now", "throttled_now", "status"])
        self.sample()
        self._write_row()
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="HealthMonitorThread", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        if self._file is not None and not self._file.closed:
            self._file.close()

    def summary(self) -> dict:
        return {
            "cpu_temp_c": self.cpu_temp_c,
            "max_cpu_temp_c": self.max_cpu_temp_c,
            "cpu_freq_mhz": self.cpu_freq_mhz,
            "throttled_hex": f"0x{self.throttled:x}" if self.throttled is not None else None,
            "throttled_seen_hex": f"0x{self.throttled_seen:x}",
            "status": describe_throttled(self.throttled),
            "run_summary": describe_run_flags(self.throttled_seen),
        }

    def _write_row(self) -> None:
        now_ns = time.monotonic_ns()
        flags = self.throttled
        self._writer.writerow([
            now_ns,
            now_ns - self.origin_ns if self.origin_ns is not None else "",
            datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            f"{self.cpu_temp_c:.1f}" if self.cpu_temp_c is not None else "",
            f"{self.cpu_freq_mhz:.0f}" if self.cpu_freq_mhz is not None else "",
            f"0x{flags:x}" if flags is not None else "",
            int(bool(flags & UNDERVOLTAGE_NOW)) if flags is not None else "",
            int(bool(flags & THROTTLED_NOW)) if flags is not None else "",
            describe_throttled(flags),
        ])
        self._file.flush()
        for fd in [self._file.fileno()] + self._sync_fds:
            try:
                os.fsync(fd)
            except OSError:
                pass

    def _worker(self) -> None:
        next_t = time.monotonic() + self.period_s
        while self._running:
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(min(delay, 0.2))
                continue
            next_t += self.period_s
            try:
                self.sample()
                self._write_row()
            except Exception:
                # Health logging must never interrupt sensor capture.
                pass
