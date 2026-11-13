#!/usr/bin/env python3
"""Live view of calibrated MPU-6500 readings, using the calibration file from imu_calibrate.py.

Keep the sensor still to check the calibration: |A| should read ~1.000 g in any orientation
and the gyroscope ~0 deg/s.
"""

import argparse
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "DataCollector"))
from imu_driver import Imu, load_calibration  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Print calibrated IMU readings")
    parser.add_argument("--calibration", type=Path, default=None, help="Calibration JSON path")
    args = parser.parse_args()

    calibration, path = load_calibration(args.calibration)
    if path is None:
        print("[!] No calibration file found; showing UNCALIBRATED values. Run imu_calibrate.py first.")
    imu = Imu(accel_range_g=calibration.accel_range_g or 8,
              gyro_range_dps=calibration.gyro_range_dps or 1000,
              dlpf_cfg=calibration.dlpf_cfg if calibration.dlpf_cfg is not None else 3,
              calibration=calibration)
    print(f"IMU config: {imu.config_summary()}")
    print(f"Calibration: {calibration.method} ({path or 'missing'}, created {calibration.created_utc or '-'})")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            ax, ay, az, gx, gy, gz = imu.read()
            acceleration = math.sqrt(ax ** 2 + ay ** 2 + az ** 2)
            angular_velocity = math.sqrt(gx ** 2 + gy ** 2 + gz ** 2)
            print(f"ACC: X={ax:+.3f}g Y={ay:+.3f}g Z={az:+.3f}g | "
                  f"GYRO: X={gx:+.2f} Y={gy:+.2f} Z={gz:+.2f} deg/s | "
                  f"|A|={acceleration:.3f}g |G|={angular_velocity:.2f}")
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nCalibrated IMU test stopped.")
    finally:
        imu.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
