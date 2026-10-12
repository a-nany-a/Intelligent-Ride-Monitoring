#!/usr/bin/env python3
"""MPU-6500 IMU driver shared by the collector and the calibration tools.

- Configures full-scale range and the on-chip digital low-pass filter (anti-aliasing)
  explicitly instead of relying on power-on defaults (+-2 g / +-250 deg/s, which clip on
  a two-wheeler, and a 250-460 Hz bandwidth, which aliases engine vibration at 104 Hz).
- Loads calibration (accelerometer bias + scale, gyroscope bias) from a JSON file that is
  produced on the actual sensor by Code/Testing/imu_calibrate.py. Nothing is hardcoded.
- Provides a stationary capture used at the start of every run to re-estimate gyroscope
  bias (it drifts with temperature) and to record the mounting orientation (gravity vector).
"""

import json
import math
import statistics
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

I2C_BUS, MPU_ADDRESS = 1, 0x68

REG_SMPLRT_DIV = 0x19
REG_CONFIG = 0x1A
REG_GYRO_CONFIG = 0x1B
REG_ACCEL_CONFIG = 0x1C
REG_ACCEL_CONFIG2 = 0x1D
REG_ACCEL_XOUT_H = 0x3B
REG_PWR_MGMT_1 = 0x6B
REG_WHO_AM_I = 0x75

WHO_AM_I_MPU6500 = 0x70
WHO_AM_I_MPU6050 = 0x68

# Full-scale range -> (register value, LSB per unit). MPU-6500 datasheet / register map.
ACCEL_RANGES = {2: (0x00, 16384.0), 4: (0x08, 8192.0), 8: (0x10, 4096.0), 16: (0x18, 2048.0)}
GYRO_RANGES = {250: (0x00, 131.0), 500: (0x08, 65.5), 1000: (0x10, 32.8), 2000: (0x18, 16.4)}

# DLPF_CFG -> (gyro bandwidth Hz, gyro delay ms) and A_DLPF_CFG -> (accel bandwidth Hz, accel delay ms).
GYRO_DLPF = {0: (250, 0.97), 1: (184, 2.9), 2: (92, 3.9), 3: (41, 5.9), 4: (20, 9.9), 5: (10, 17.85), 6: (5, 33.48)}
ACCEL_DLPF = {0: (218.1, 1.88), 1: (218.1, 1.88), 2: (99, 2.88), 3: (44.8, 4.88), 4: (21.2, 8.87), 5: (10.2, 16.83), 6: (5.05, 32.48)}

DEFAULT_ACCEL_RANGE_G = 8
DEFAULT_GYRO_RANGE_DPS = 1000
DEFAULT_DLPF_CFG = 3  # ~41 Hz gyro / ~45 Hz accel: below the 52 Hz Nyquist limit of 104 Hz sampling

DEFAULT_CALIBRATION_PATH = Path(__file__).resolve().parent / "imu_calibration.json"

# Stationary-capture acceptance thresholds (standard deviation over the capture window).
STILL_GYRO_STD_DPS = 1.5
STILL_ACCEL_STD_G = 0.03


@dataclass
class ImuCalibration:
    """Per-sensor calibration in physical units: a = (raw - bias) / scale, w = raw - bias."""
    accel_bias_g: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    accel_scale: List[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    gyro_bias_dps: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    method: str = "none"
    created_utc: str = ""
    who_am_i: Optional[str] = None
    accel_range_g: Optional[int] = None
    gyro_range_dps: Optional[int] = None
    dlpf_cfg: Optional[int] = None
    temperature_c: Optional[float] = None
    positions: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "ImuCalibration":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, path: Path) -> None:
        if not self.created_utc:
            self.created_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        Path(path).write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    def apply(self, raw: Tuple[float, ...], gyro_bias_dps: Optional[List[float]] = None) -> Tuple[float, ...]:
        gb = gyro_bias_dps if gyro_bias_dps is not None else self.gyro_bias_dps
        ax, ay, az, gx, gy, gz = raw
        return (
            (ax - self.accel_bias_g[0]) / self.accel_scale[0],
            (ay - self.accel_bias_g[1]) / self.accel_scale[1],
            (az - self.accel_bias_g[2]) / self.accel_scale[2],
            gx - gb[0],
            gy - gb[1],
            gz - gb[2],
        )


def load_calibration(path: Optional[Path] = None) -> Tuple[ImuCalibration, Optional[Path]]:
    """Return (calibration, path). Falls back to an identity calibration if the file is missing."""
    path = Path(path) if path else DEFAULT_CALIBRATION_PATH
    if path.exists():
        return ImuCalibration.load(path), path
    return ImuCalibration(method="uncalibrated"), None


def _signed_16(high: int, low: int) -> int:
    value = (high << 8) | low
    return value - 65536 if value >= 32768 else value


class Imu:
    """MPU-6500 / MPU-6050 over I2C with explicit configuration and file-based calibration."""

    def __init__(self, bus_id=I2C_BUS, address=MPU_ADDRESS,
                 accel_range_g=DEFAULT_ACCEL_RANGE_G, gyro_range_dps=DEFAULT_GYRO_RANGE_DPS,
                 dlpf_cfg=DEFAULT_DLPF_CFG, calibration: Optional[ImuCalibration] = None):
        try:
            from smbus2 import SMBus
        except ImportError as error:
            raise RuntimeError("Install smbus2: python3 -m pip install smbus2") from error

        if accel_range_g not in ACCEL_RANGES:
            raise ValueError(f"accel_range_g must be one of {sorted(ACCEL_RANGES)}")
        if gyro_range_dps not in GYRO_RANGES:
            raise ValueError(f"gyro_range_dps must be one of {sorted(GYRO_RANGES)}")
        if dlpf_cfg not in GYRO_DLPF:
            raise ValueError(f"dlpf_cfg must be one of {sorted(GYRO_DLPF)}")

        self.bus_id = bus_id
        self.address = address
        self.accel_range_g = accel_range_g
        self.gyro_range_dps = gyro_range_dps
        self.dlpf_cfg = dlpf_cfg
        self.accel_lsb = ACCEL_RANGES[accel_range_g][1]
        self.gyro_lsb = GYRO_RANGES[gyro_range_dps][1]
        self.calibration = calibration or ImuCalibration(method="uncalibrated")
        self.runtime_gyro_bias_dps: Optional[List[float]] = None

        self.bus = SMBus(bus_id)
        self.bus.write_byte_data(self.address, REG_PWR_MGMT_1, 0x00)  # wake, internal oscillator
        time.sleep(0.1)
        self.who_am_i = self.identity()
        self._configure()

        self._last_raw = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        self._last_reading = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        self._consecutive_errors = 0
        self.last_read_ok = True

    def _configure(self) -> None:
        writes = [
            (REG_SMPLRT_DIV, 0x00),
            (REG_CONFIG, self.dlpf_cfg),
            (REG_GYRO_CONFIG, GYRO_RANGES[self.gyro_range_dps][0]),  # FCHOICE_B = 00 keeps DLPF on
            (REG_ACCEL_CONFIG, ACCEL_RANGES[self.accel_range_g][0]),
        ]
        if self.who_am_i != WHO_AM_I_MPU6050:  # ACCEL_CONFIG2 does not exist on the MPU-6050
            writes.append((REG_ACCEL_CONFIG2, self.dlpf_cfg))
        for register, value in writes:
            self.bus.write_byte_data(self.address, register, value)
        time.sleep(0.05)
        for register, value in writes:
            readback = self.bus.read_byte_data(self.address, register)
            if readback & 0x1F != value & 0x1F:
                raise RuntimeError(f"IMU register 0x{register:02X} readback 0x{readback:02X} != 0x{value:02X}")

    def identity(self) -> int:
        return self.bus.read_byte_data(self.address, REG_WHO_AM_I)

    @property
    def group_delay_ms(self) -> float:
        """Average filter delay of the on-chip DLPF (accel and gyro differ slightly)."""
        accel_delay = ACCEL_DLPF[self.dlpf_cfg][1] if self.who_am_i != WHO_AM_I_MPU6050 else GYRO_DLPF[self.dlpf_cfg][1]
        return (GYRO_DLPF[self.dlpf_cfg][1] + accel_delay) / 2.0

    def config_summary(self) -> dict:
        return {
            "who_am_i": f"0x{self.who_am_i:02X}",
            "accel_range_g": self.accel_range_g,
            "gyro_range_dps": self.gyro_range_dps,
            "dlpf_cfg": self.dlpf_cfg,
            "gyro_bandwidth_hz": GYRO_DLPF[self.dlpf_cfg][0],
            "accel_bandwidth_hz": ACCEL_DLPF[self.dlpf_cfg][0],
            "group_delay_ms": round(self.group_delay_ms, 2),
        }

    def read_raw(self) -> Tuple[Tuple[float, ...], float, bool]:
        """Return ((ax, ay, az [g], gx, gy, gz [deg/s]) unscaled by calibration, temperature C, ok).

        Retries transient I2C glitches; holds the last value (ok=False) for short outages.
        """
        data = None
        for attempt in range(3):
            try:
                data = self.bus.read_i2c_block_data(self.address, REG_ACCEL_XOUT_H, 14)
                self._consecutive_errors = 0
                break
            except OSError:
                if attempt < 2:
                    time.sleep(0.0005)
                else:
                    self._consecutive_errors += 1
                    if self._consecutive_errors > 25:
                        raise
                    return self._last_raw, float("nan"), False

        values = [_signed_16(data[i], data[i + 1]) for i in range(0, 14, 2)]
        raw = (
            values[0] / self.accel_lsb, values[1] / self.accel_lsb, values[2] / self.accel_lsb,
            values[4] / self.gyro_lsb, values[5] / self.gyro_lsb, values[6] / self.gyro_lsb,
        )
        temperature_c = values[3] / 333.87 + 21.0
        self._last_raw = raw
        return raw, temperature_c, True

    def read(self) -> Tuple[float, ...]:
        """Calibrated (ax, ay, az [g], gx, gy, gz [deg/s]). Sets self.last_read_ok."""
        raw, _, ok = self.read_raw()
        self.last_read_ok = ok
        if not ok:
            return self._last_reading
        self._last_reading = self.calibration.apply(raw, self.runtime_gyro_bias_dps)
        return self._last_reading

    def capture_stationary(self, seconds: float, rate_hz: float = 100.0) -> dict:
        """Average raw readings while the sensor is held still; reports noise to judge stillness."""
        n = max(10, int(seconds * rate_hz))
        period = 1.0 / rate_hz
        samples, temps = [], []
        next_t = time.perf_counter()
        for _ in range(n):
            raw, temp, ok = self.read_raw()
            if ok:
                samples.append(raw)
                temps.append(temp)
            next_t += period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
        if len(samples) < n // 2:
            raise RuntimeError("Too many I2C errors during stationary capture")
        columns = list(zip(*samples))
        means = [statistics.fmean(c) for c in columns]
        stds = [statistics.pstdev(c) for c in columns]
        return {
            "samples": len(samples),
            "raw_mean": means,
            "raw_std": stds,
            "temperature_c": statistics.fmean(temps),
            "is_still": max(stds[3:]) < STILL_GYRO_STD_DPS and max(stds[:3]) < STILL_ACCEL_STD_G,
        }

    def estimate_runtime_bias(self, seconds: float) -> dict:
        """Re-estimate gyro bias for this run and record the mounting gravity vector.

        Only adopts the new gyro bias if the vehicle was actually still; otherwise keeps the
        calibration-file bias and reports why.
        """
        capture = self.capture_stationary(seconds)
        raw_mean = capture["raw_mean"]
        accel_cal = self.calibration.apply(tuple(raw_mean), [0.0, 0.0, 0.0])[:3]
        g_norm = math.sqrt(sum(a * a for a in accel_cal))
        result = {
            "still_seconds": seconds,
            "is_still": capture["is_still"],
            "gyro_std_dps": [round(s, 4) for s in capture["raw_std"][3:]],
            "accel_std_g": [round(s, 5) for s in capture["raw_std"][:3]],
            "temperature_c": round(capture["temperature_c"], 2),
            "gravity_vector_g": [round(a, 5) for a in accel_cal],
            "gravity_norm_g": round(g_norm, 5),
        }
        if capture["is_still"]:
            self.runtime_gyro_bias_dps = list(raw_mean[3:])
            result["gyro_bias_source"] = "runtime_stationary_capture"
        else:
            self.runtime_gyro_bias_dps = None
            result["gyro_bias_source"] = "calibration_file"
        result["gyro_bias_dps"] = [round(b, 5) for b in (self.runtime_gyro_bias_dps or self.calibration.gyro_bias_dps)]
        return result

    def close(self):
        try:
            self.bus.close()
        except Exception:
            pass
