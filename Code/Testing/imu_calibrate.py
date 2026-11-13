#!/usr/bin/env python3
"""Six-position calibration for the MPU-6500 (accelerometer bias + scale, gyroscope bias).

The sensor is placed still in six orientations so that each axis points straight up and
straight down once. For every axis i, with u_i / d_i the mean reading when that axis
points up / down:

    bias_i  = (u_i + d_i) / 2        (zero-g offset)
    scale_i = (u_i - d_i) / 2        (reading per 1 g, ideally 1.0)

Corrected acceleration is a_i = (raw_i - bias_i) / scale_i. Gyroscope bias is the mean
gyro reading across all six still positions. A single flat measurement (the previous
method) can only find bias, and only if the board is perfectly level; this method
needs neither assumption.

Results are written to Code/DataCollector/imu_calibration.json, which sensor_logger.py
loads at startup. Calibrate with the same range / filter settings used for collection,
ideally with the IMU already inside its enclosure (use the flat faces of the case).
"""

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "DataCollector"))
from imu_driver import (ACCEL_RANGES, DEFAULT_ACCEL_RANGE_G, DEFAULT_CALIBRATION_PATH,  # noqa: E402
                        DEFAULT_DLPF_CFG, DEFAULT_GYRO_RANGE_DPS, GYRO_DLPF, GYRO_RANGES, Imu,
                        ImuCalibration, assess_calibration, print_calibration_verdict)

POSITIONS = [
    ("+Z", 2, +1, "flat, chip/components facing UP"),
    ("-Z", 2, -1, "flat, upside down (chip facing DOWN)"),
    ("+X", 0, +1, "on its edge, X-axis arrow pointing UP"),
    ("-X", 0, -1, "on its edge, X-axis arrow pointing DOWN"),
    ("+Y", 1, +1, "on its edge, Y-axis arrow pointing UP"),
    ("-Y", 1, -1, "on its edge, Y-axis arrow pointing DOWN"),
]
AXES = "XYZ"


def parse_args():
    parser = argparse.ArgumentParser(description="Six-position MPU-6500 calibration")
    parser.add_argument("--output", type=Path, default=DEFAULT_CALIBRATION_PATH, help="Calibration JSON path")
    parser.add_argument("--seconds", type=float, default=4.0, help="Averaging time per position (default: 4)")
    parser.add_argument("--accel-range", type=int, default=DEFAULT_ACCEL_RANGE_G, choices=sorted(ACCEL_RANGES))
    parser.add_argument("--gyro-range", type=int, default=DEFAULT_GYRO_RANGE_DPS, choices=sorted(GYRO_RANGES))
    parser.add_argument("--dlpf", type=int, default=DEFAULT_DLPF_CFG, choices=sorted(GYRO_DLPF))
    return parser.parse_args()


def measure_position(imu: Imu, label: str, axis: int, sign: int, description: str, seconds: float) -> dict:
    """Prompt, then average a still capture; repeat until it is still and the right axis is vertical."""
    needs_reconnect = False
    while True:
        input(f"\n[{label}] Place the IMU {description}. Hold it completely still and press Enter...")
        try:
            if needs_reconnect:
                imu.reconnect()
                needs_reconnect = False
            imu.capture_stationary(0.5)  # let hands settle and the filter flush
            capture = imu.capture_stationary(seconds)
        except (OSError, RuntimeError) as error:
            needs_reconnect = True
            print(f"    [!] Lost the IMU on the I2C bus: {error}")
            print("    [!] This is a WIRING fault (it happens when the board is moved). Secure the wires, "
                  "then press Enter to retry this position.")
            continue
        mean = capture["raw_mean"]
        std = capture["raw_std"]
        norm = sum(m * m for m in mean[:3]) ** 0.5
        print(f"    accel mean = ({mean[0]:+.4f}, {mean[1]:+.4f}, {mean[2]:+.4f}) g | |A| = {norm:.3f} g | "
              f"std = ({std[0]:.4f}, {std[1]:.4f}, {std[2]:.4f}) g")
        if not 0.8 < norm < 1.2:
            # Uncalibrated error is a few % at most; a still sensor cannot read far from 1 g.
            needs_reconnect = True
            print(f"    [!] |A| = {norm:.2f} g is impossible for a still sensor: readings are being corrupted on the "
                  "I2C wires (loose jumper / poor contact / long wires). Fix the wiring and retry.")
            continue
        if not capture["is_still"]:
            print("    [!] Sensor moved during capture. Retrying this position.")
            continue
        if mean[axis] * sign < 0.8:
            dominant = max(range(3), key=lambda i: abs(mean[i]))
            facing = ("+" if mean[dominant] > 0 else "-") + AXES[dominant]
            print(f"    [!] Expected {label} up but {facing} is up. Re-orient and retry.")
            continue
        return capture


def main() -> int:
    args = parse_args()
    try:
        imu = Imu(accel_range_g=args.accel_range, gyro_range_dps=args.gyro_range, dlpf_cfg=args.dlpf,
                  calibration=ImuCalibration(method="uncalibrated"))
    except RuntimeError as error:
        print(f"[!] {error}")
        return 1
    print("MPU-6500 Six-Position Calibration")
    print("=================================")
    print(f"IMU config: {imu.config_summary()}")
    print("Use a flat, level, vibration-free surface. Press Ctrl+C to abort.")

    captures = {}
    try:
        for label, axis, sign, description in POSITIONS:
            captures[label] = measure_position(imu, label, axis, sign, description, args.seconds)
    except KeyboardInterrupt:
        print("\nCalibration cancelled; nothing was saved.")
        return 1
    finally:
        imu.close()

    bias, scale = [], []
    for axis_index, axis in enumerate(AXES):
        up = captures[f"+{axis}"]["raw_mean"][axis_index]
        down = captures[f"-{axis}"]["raw_mean"][axis_index]
        bias.append((up + down) / 2.0)
        scale.append((up - down) / 2.0)

    gyro_bias = [statistics.fmean(c["raw_mean"][3 + i] for c in captures.values()) for i in range(3)]
    temperature = statistics.fmean(c["temperature_c"] for c in captures.values())

    calibration = ImuCalibration(
        accel_bias_g=bias,
        accel_scale=scale,
        gyro_bias_dps=gyro_bias,
        method="six_position",
        who_am_i=f"0x{imu.who_am_i:02X}",
        accel_range_g=args.accel_range,
        gyro_range_dps=args.gyro_range,
        dlpf_cfg=args.dlpf,
        temperature_c=round(temperature, 2),
        positions={k: {"raw_mean": v["raw_mean"], "raw_std": v["raw_std"]} for k, v in captures.items()},
    )

    print("\nCALIBRATION RESULTS")
    print("===================")
    for i, axis in enumerate(AXES):
        print(f"Accel {axis}: bias = {bias[i]:+.4f} g | scale = {scale[i]:.4f}")
    print(f"Gyro bias: ({gyro_bias[0]:+.3f}, {gyro_bias[1]:+.3f}, {gyro_bias[2]:+.3f}) deg/s at {temperature:.1f} C")

    # Every still position should read |a| = 1 g after correction; same check sensor_logger.py runs.
    verdict = assess_calibration(calibration, args.output, args.accel_range, args.gyro_range, args.dlpf)
    print()
    print_calibration_verdict(verdict)

    if verdict["status"] != "SUCCESSFUL":
        answer = input("Calibration is UNSUCCESSFUL. Save it anyway? [y/N] ").strip().lower()
        if answer != "y":
            print(f"Not saved. Existing file (if any) left unchanged: {args.output}")
            return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    calibration.save(args.output)
    print(f"\nCalibration saved to: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
