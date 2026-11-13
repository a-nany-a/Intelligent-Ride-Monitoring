import time
import math
from smbus2 import SMBus

BUS = 1
ADDRESS = 0x68

PWR_MGMT_1 = 0x6B
WHO_AM_I = 0x75
ACCEL_XOUT_H = 0x3B
GYRO_XOUT_H = 0x43

bus = SMBus(BUS)

# Wake up the MPU-6500
bus.write_byte_data(ADDRESS, PWR_MGMT_1, 0x00)
time.sleep(0.1)

# Check that the sensor is responding
who = bus.read_byte_data(ADDRESS, WHO_AM_I)
print(f"WHO_AM_I = 0x{who:02X}")

def read_word(register):
    high = bus.read_byte_data(ADDRESS, register)
    low = bus.read_byte_data(ADDRESS, register + 1)

    value = (high << 8) | low

    if value >= 32768:
        value -= 65536

    return value

try:
    while True:
        # Read accelerometer
        ax_raw = read_word(ACCEL_XOUT_H)
        ay_raw = read_word(ACCEL_XOUT_H + 2)
        az_raw = read_word(ACCEL_XOUT_H + 4)

        # Read gyroscope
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

        # Magnitudes
        acceleration = math.sqrt(ax**2 + ay**2 + az**2)
        angular_velocity = math.sqrt(gx**2 + gy**2 + gz**2)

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
    print("\nIMU test stopped.")

finally:
    bus.close()
