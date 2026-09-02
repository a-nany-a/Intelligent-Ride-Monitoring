import serial
import pynmea2
import csv
import time

gps = serial.Serial("/dev/serial0", 9600, timeout=1)

with open("gps_data.csv", "w", newline="") as file:
    writer = csv.writer(file)

    writer.writerow([
        "timestamp",
        "latitude",
        "longitude",
        "speed_knots",
        "course",
        "fix_status"
    ])

    print("GPS logger started. Press Ctrl+C to stop.")

    try:
        while True:
            line = gps.readline().decode("ascii", errors="replace").strip()

            if line.startswith("$GPRMC") or line.startswith("$GNRMC"):
                try:
                    msg = pynmea2.parse(line)

                    if msg.status == "A":
                        status = "VALID"
                    else:
                        status = "NO FIX"

                    writer.writerow([
                        time.time(),
                        msg.latitude,
                        msg.longitude,
                        msg.spd_over_grnd,
                        msg.true_course,
                        status
                    ])

                    file.flush()

                    print(
                        f"Status: {status} | "
                        f"Lat: {msg.latitude} | "
                        f"Lon: {msg.longitude} | "
                        f"Speed: {msg.spd_over_grnd} knots"
                    )

                except pynmea2.ParseError:
                    pass

    except KeyboardInterrupt:
        print("\nGPS logging stopped.")
