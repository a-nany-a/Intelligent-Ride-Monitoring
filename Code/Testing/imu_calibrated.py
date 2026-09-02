import time
import math
from smbus2 import SMBus

BUS = 1
ADDRESS = 0x68

PWR_MGMT_1 = 0x6B
WHO_AM_I = 0x75
ACCEL_XOUT_H = 0x3B
GYRO_XOUT_H = 0x43

# Calibration values from imu_calibration.txt
AX_OFFSET = -0.0374140625
AY_OFFSET = 0.02497607421875
AZ_OFFSET = 0.09960644531250007

GX_OFFSET = 4.832687022900762
GY_OFFSET = 1.3771603053435109
GZ_OFFSET = -1.0518167938931298

bus = SMBus(BUS)

# Wake up MPU-6500
bus.write_byte_data(ADDRESS, PWR_MGMT_1, 0x00)
time.sleep(0.1)

who = bus.read_byte_data(ADDRESS, WHO_AM_I)
print(f"WHO_AM_I = 0x{who:02X}")
print("Calibrated IMU readings")
print("Keep the sensor still to check the calibration.")
print("Press Ctrl+C to stop.\n")


def read_word(register):
    high = bus.read_byte_data(ADDRESS, register)
    low = bus.read_byte_data(ADDRESS, register + 1)

    value = (high << 8) | low

    if value >= 32768:
        value -= 65536

    return value


try:
    while True:

        # Read raw accelerometer
        ax_raw = read_word(ACCEL_XOUT_H)
        ay_raw = read_word(ACCEL_XOUT_H + 2)
        az_raw = read_word(ACCEL_XOUT_H + 4)

        # Read raw gyroscope
        gx_raw = read_word(GYRO_XOUT_H)
        gy_raw = read_word(GYRO_XOUT_H + 2)
        gz_raw = read_word(GYRO_XOUT_H + 4)

        # Convert raw values
        ax = ax_raw / 16384.0
        ay = ay_raw / 16384.0
        az = az_raw / 16384.0

        gx = gx_raw / 131.0
        gy = gy_raw / 131.0
        gz = gz_raw / 131.0

        # Apply calibration
        ax -= AX_OFFSET
        ay -= AY_OFFSET
        az -= AZ_OFFSET

        gx -= GX_OFFSET
        gy -= GY_OFFSET
        gz -= GZ_OFFSET

        # Calculate magnitudes
        acceleration = math.sqrt(
            ax**2 + ay**2 + az**2
        )

        angular_velocity = math.sqrt(
            gx**2 + gy**2 + gz**2
        )

        print(
            f"ACC: X={ax:+.3f}g "
            f"Y={ay:+.3f}g "
            f"Z={az:+.3f}g | "
            f"GYRO: X={gx:+.2f} "
            f"Y={gy:+.2f} "
            f"Z={gz:+.2f} deg/s | "
            f"|A|={acceleration:.3f}g "
            f"|G|={angular_velocity:.2f}"
        )

        time.sleep(0.1)

except KeyboardInterrupt:
    print("\nCalibrated IMU test stopped.")

finally:
    bus.close()
