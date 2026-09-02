import time
from smbus2 import SMBus

BUS = 1
ADDRESS = 0x68

PWR_MGMT_1 = 0x6B
ACCEL_XOUT_H = 0x3B
GYRO_XOUT_H = 0x43

bus = SMBus(BUS)

# Wake up MPU-6500
bus.write_byte_data(ADDRESS, PWR_MGMT_1, 0x00)
time.sleep(0.1)


def read_word(register):
    high = bus.read_byte_data(ADDRESS, register)
    low = bus.read_byte_data(ADDRESS, register + 1)

    value = (high << 8) | low

    if value >= 32768:
        value -= 65536

    return value


print("MPU-6500 Calibration")
print("====================")
print()
print("Keep the sensor COMPLETELY STILL.")
print("Place it on a flat, stable surface.")
print("Starting in 5 seconds...")

for i in range(5, 0, -1):
    print(i)
    time.sleep(1)

print()
print("Collecting 500 samples...")
print("DO NOT MOVE THE SENSOR.")
print()

ax_sum = ay_sum = az_sum = 0
gx_sum = gy_sum = gz_sum = 0

samples = 500

try:
    for _ in range(samples):

        ax = read_word(ACCEL_XOUT_H) / 16384.0
        ay = read_word(ACCEL_XOUT_H + 2) / 16384.0
        az = read_word(ACCEL_XOUT_H + 4) / 16384.0

        gx = read_word(GYRO_XOUT_H) / 131.0
        gy = read_word(GYRO_XOUT_H + 2) / 131.0
        gz = read_word(GYRO_XOUT_H + 4) / 131.0

        ax_sum += ax
        ay_sum += ay
        az_sum += az

        gx_sum += gx
        gy_sum += gy
        gz_sum += gz

        time.sleep(0.01)

    ax_avg = ax_sum / samples
    ay_avg = ay_sum / samples
    az_avg = az_sum / samples

    gx_avg = gx_sum / samples
    gy_avg = gy_sum / samples
    gz_avg = gz_sum / samples

    print("CALIBRATION RESULTS")
    print("===================")
    print(f"Average Ax = {ax_avg:+.4f} g")
    print(f"Average Ay = {ay_avg:+.4f} g")
    print(f"Average Az = {az_avg:+.4f} g")
    print()
    print(f"Gyro X bias = {gx_avg:+.4f} deg/s")
    print(f"Gyro Y bias = {gy_avg:+.4f} deg/s")
    print(f"Gyro Z bias = {gz_avg:+.4f} deg/s")

    # Save calibration values
    with open("imu_calibration.txt", "w") as f:
        f.write(f"AX_OFFSET={ax_avg}\n")
        f.write(f"AY_OFFSET={ay_avg}\n")
        f.write(f"AZ_OFFSET={az_avg - 1.0}\n")
        f.write(f"GX_OFFSET={gx_avg}\n")
        f.write(f"GY_OFFSET={gy_avg}\n")
        f.write(f"GZ_OFFSET={gz_avg}\n")

    print()
    print("Calibration saved to:")
    print("imu_calibration.txt")

except KeyboardInterrupt:
    print("\nCalibration cancelled.")

finally:
    bus.close()
