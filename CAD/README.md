# 3D Printable Multi-Sensor Two-Wheeler Enclosure Rig

Modular, vibration-damped 3D CAD enclosure system specifically engineered for the **Two-Wheeler Driving Event Recognition & Quality Determination** project.

---

## 1. Files in this Directory

| File | Type | Description |
| :--- | :--- | :--- |
| **[`sensor_rig_model.scad`](sensor_rig_model.scad)** | OpenSCAD | Fully parametric source CAD model. Allows customizing wall thickness, hole sizes, and mast height. |
| **[`generate_stl.py`](generate_stl.py)** | Python Script | Standalone generator that compiles and exports all 4 binary STL files with zero dependencies. |
| **[`main_enclosure_base.stl`](main_enclosure_base.stl)** | 3D Model | Base housing for Raspberry Pi 4, MPU-6500 IMU, forward Camera Module 3 slot, and port access. |
| **[`main_enclosure_lid.stl`](main_enclosure_lid.stl)** | 3D Model | Ventilated top cover with angled cooling louvers and USB power cable relief. |
| **[`elevated_gps_mast_pod.stl`](elevated_gps_mast_pod.stl)** | 3D Model | **135mm elevated mast + 60×60mm ground plane pod** to completely eliminate Pi 4 / camera EMI. |
| **[`handlebar_mount_bracket.stl`](handlebar_mount_bracket.stl)** | 3D Model | Vibration-isolated baseplate with handlebar cradle (22.2 / 25.4 mm) and dual zip-tie slots. |

---

## 2. Engineering Features & Problem Resolutions

### A. Elevated GPS Antenna Mast (Solves Satellite Disconnection)
* **The Problem:** The NEO-6M ceramic antenna was previously mounted inside or right next to the Raspberry Pi 4 board and Camera Module 3 ribbon cable. The intense broadband RF noise at 1575 MHz flooded the receiver, dropping satellites to 0 whenever moving.
* **The CAD Solution:** 
  1. The antenna is mounted on a **135 mm elevated hollow mast** that sockets into the rear-left corner of the enclosure.
  2. The top pod contains a **62×62 mm recessed tray** designed to hold a piece of aluminum foil or copper tape (ground plane), which boosts antenna gain by **+6 to +10 dB SNR**.
  3. The ceramic patch antenna sits in a dedicated central pocket facing **directly up at the zenith (sky)**.
  4. The hollow core routes the thin coax antenna wire safely down inside the mast into the enclosure.

### B. Vibration Isolation (Slide 9: 40–50 Shore A Damper Balls)
* 4 corner tabs on the base enclosure mate via **M3 rubber anti-vibration damper balls** to the handlebar bracket.
* This mechanically decouples the Raspberry Pi and IMU from high-frequency road bumps and motorcycle engine rumble.

### C. Rigid MPU-6500 Floor Mount
* The IMU breakout board mounts rigidly to dedicated floor standoffs right next to the camera.
* Rigid mounting ensures the accelerometer and gyroscope measure true vehicle chassis dynamics rather than loose enclosure flexing.

### D. Forward-Facing Camera Module 3 Slot
* Front wall features a **13 mm circular lens aperture** positioned 18 mm from the floor.
* Internal slot holds the Camera Module 3 firmly pointed at the forward road scene with M2 mounting holes.

---

## 3. Recommended 3D Printing Settings

| Parameter | Recommended Value | Notes |
| :--- | :--- | :--- |
| **Material** | **PETG or ABS / ASA** | **Avoid PLA.** PLA softens at 50°C and will warp in direct sunlight or under engine heat on a two-wheeler. |
| **Layer Height** | `0.20 mm` | Balances strength, detail, and print time. |
| **Perimeters (Walls)** | `4 walls` | Critical for mechanical rigidity under road vibration. |
| **Infill Density** | `25% - 30%` | **Gyroid** or **Cubic** infill recommended for isotropic strength. |
| **Top / Bottom Layers**| `5 layers` | Ensures watertight top and bottom surfaces. |
| **Supports** | Tree / Organic Supports | Only needed under the front camera aperture and mast flare. Base floor prints flat. |

---

## 4. Hardware Bill of Materials (BOM)

| Item | Quantity | Purpose |
| :--- | :---: | :--- |
| **M3 Rubber Damper Balls** | 4 | 40–50 Shore A rubber balls connecting base to handlebar mount. |
| **M2.5 × 6mm Screws** | 4 | Secures Raspberry Pi 4 to base standoffs. |
| **M3 × 6mm Screws** | 2 | Secures MPU-6500 IMU to floor standoffs. |
| **M3 × 12mm Screws** | 4 | Fastens the ventilated lid to the base enclosure. |
| **M3 × 16mm Bolt & Nut** | 1 | Cross-bolt locking the elevated GPS mast into the socket. |
| **Heavy-Duty Zip-Ties (6mm)** | 2–4 | Straps handlebar bracket securely to bike handlebars or mirror stalk. |
| **Aluminum Foil / Copper Tape** | 60×60 mm | Placed under the ceramic antenna in the pod tray for ground plane. |

---

## 5. Assembly Instructions

1. **Ground Plane & Antenna:**
   - Cut a 60×60 mm square of kitchen aluminum foil or copper tape.
   - Stick it flat onto the recessed tray of the [`elevated_gps_mast_pod.stl`](elevated_gps_mast_pod.stl).
   - Feed the thin coax antenna connector through the central hole down the hollow mast.
   - Stick the 25×25 mm ceramic patch antenna in the center pocket (ceramic side facing UP).
2. **Mast Installation:**
   - Slide the bottom of the mast into the rear-left socket of [`main_enclosure_base.stl`](main_enclosure_base.stl).
   - Insert an M3 × 16mm cross-bolt through the locking hole and tighten the nut.
3. **Sensor & Pi Installation:**
   - Mount the Camera Module 3 into the front slot with lens protruding through the aperture.
   - Screw the MPU-6500 IMU onto the base floor standoffs using 2× M3 screws.
   - Screw the Raspberry Pi 4 onto the 4× M2.5 standoffs.
   - Plug the antenna coax u.FL connector onto the NEO-6M board and connect GPIO jumper wires.
4. **Vibration Dampers & Mounting:**
   - Press the 4 rubber damper balls into the 4 corner sockets of [`handlebar_mount_bracket.stl`](handlebar_mount_bracket.stl).
   - Snap the base enclosure tabs over the top flanges of the damper balls.
   - Strap the bracket onto the two-wheeler handlebars using heavy-duty zip-ties or M4 clamp bolts.
5. **Lid Installation:**
   - Route the USB-C power bank cable through the rear relief slot and screw down the lid using 4× M3 screws.

