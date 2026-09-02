import csv
import time
from datetime import datetime

import serial
import pynmea2
from smbus2 import SMBus


# =========================
# Configuration
# =========================

I2C_BUS = 1
MPU_ADDRESS = 0x68

GPS_PORT = "/dev/serial0"
GPS_BAUDRATE = 9600

# Target sampling rate used by the project
SAMPLE_RATE_HZ = 104
SAMPLE_PERIOD = 1.0 / SAMPLE_RATE_HZ

# MPU-6500 registers
PWR_MGMT_1 = 0x6B
ACCEL_XOUT_H = 0x3B


# =========================
# IMU calibration
# =========================

AX_OFFSET = -0.0374140625
AY_OFFSET = 0.02497607421875
AZ_OFFSET = 0.09960644531250007

GX_OFFSET = 4.832687022900762
GY_OFFSET = 1.3771603053435108
GZ_OFFSET = -1.0518167938931298


# =========================
# Initialise IMU
# =========================

bus = SMBus(I2C_BUS)

# Wake up MPU-6500
bus.write_byte_data(MPU_ADDRESS, PWR_MGMT_1, 0x00)
time.sleep(0.1)


def read_imu():
    """
    Read accelerometer and gyroscope data from the MPU-6500.

    Returns:
        ax, ay, az in g
        gx, gy, gz in degrees/second
    """

    # Read all sensor registers in one I2C transaction.
    # Registers 0x3B through 0x48 contain:
    # Accel X/Y/Z, temperature, Gyro X/Y/Z
    data = bus.read_i2c_block_data(
        MPU_ADDRESS,
        ACCEL_XOUT_H,
        14
    )

    def signed_16(high, low):
        value = (high << 8) | low
        if value >= 32768:
            value -= 65536
        return value

    ax_raw = signed_16(data[0], data[1])
    ay_raw = signed_16(data[2], data[3])
    az_raw = signed_16(data[4], data[5])

    gx_raw = signed_16(data[8], data[9])
    gy_raw = signed_16(data[10], data[11])
    gz_raw = signed_16(data[12], data[13])

    # Convert raw values and apply calibration
    ax = ax_raw / 16384.0 - AX_OFFSET
    ay = ay_raw / 16384.0 - AY_OFFSET
    az = az_raw / 16384.0 - AZ_OFFSET

    gx = gx_raw / 131.0 - GX_OFFSET
    gy = gy_raw / 131.0 - GY_OFFSET
    gz = gz_raw / 131.0 - GZ_OFFSET

    return ax, ay, az, gx, gy, gz


# =========================
# Initialise GPS
# =========================

gps = serial.Serial(
    GPS_PORT,
    baudrate=GPS_BAUDRATE,
    timeout=0
)

gps_latitude = None
gps_longitude = None
gps_speed = None
gps_course = None
gps_status = "NO FIX"


def read_gps():
    """
    Read any available GPS NMEA messages without blocking.

    Keeps the most recent valid GPS information.
    """

    global gps_latitude
    global gps_longitude
    global gps_speed
    global gps_course
    global gps_status

    while gps.in_waiting:
        line = gps.readline().decode(
            "ascii",
            errors="replace"
        ).strip()

        if line.startswith("$GPRMC") or line.startswith("$GNRMC"):
            try:
                msg = pynmea2.parse(line)

                if msg.status == "A":
                    gps_status = "VALID"
                    gps_latitude = msg.latitude
                    gps_longitude = msg.longitude
                    gps_speed = msg.spd_over_grnd
                    gps_course = msg.true_course

                else:
                    gps_status = "NO FIX"

            except pynmea2.ParseError:
                pass

    return (
        gps_latitude,
        gps_longitude,
        gps_speed,
        gps_course,
        gps_status
    )


# =========================
# Data collection
# =========================

filename = (
    "sensor_data_"
    + datetime.now().strftime("%Y%m%d_%H%M%S")
    + ".csv"
)

print("Starting DataCollector...")
print(f"Target sampling rate: {SAMPLE_RATE_HZ} Hz")
print(f"Saving data to: {filename}")
print("Press Ctrl+C to stop.")
print()


sample_count = 0
start_time = time.perf_counter()
next_sample_time = start_time

with open(filename, "w", newline="") as file:

    writer = csv.writer(file)

    writer.writerow([
        "timestamp",
        "ax_g",
        "ay_g",
        "az_g",
        "gx_deg_s",
        "gy_deg_s",
        "gz_deg_s",
        "gps_latitude",
        "gps_longitude",
        "gps_speed_knots",
        "gps_course_deg",
        "gps_status"
    ])

    try:

        while True:

            # Wait until the next scheduled sample time.
            next_sample_time += SAMPLE_PERIOD

            while time.perf_counter() < next_sample_time:
                pass

            # Timestamp the actual sample
            timestamp = time.time()

            # Read sensors
            ax, ay, az, gx, gy, gz = read_imu()

            latitude, longitude, speed, course, status = read_gps()

            # Save row
            writer.writerow([
                timestamp,
                ax,
                ay,
                az,
                gx,
                gy,
                gz,
                latitude,
                longitude,
                speed,
                course,
                status
            ])

            sample_count += 1

            # Flush periodically rather than every sample.
            if sample_count % SAMPLE_RATE_HZ == 0:
                file.flush()

                elapsed = time.perf_counter() - start_time
                actual_rate = sample_count / elapsed

                print(
                    f"Samples: {sample_count:6d} | "
                    f"Rate: {actual_rate:6.2f} Hz | "
                    f"GPS: {status}"
                )

    except KeyboardInterrupt:
        print()
        print("Data collection stopped.")

    finally:
        file.flush()
        bus.close()
        gps.close()

        elapsed = time.perf_counter() - start_time

        if elapsed > 0:
            actual_rate = sample_count / elapsed
        else:
            actual_rate = 0

        print(f"Total samples: {sample_count}")
        print(f"Average sampling rate: {actual_rate:.2f} Hz")
        print(f"Data saved to: {filename}")
