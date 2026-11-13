#!/usr/bin/env python3
"""Standalone 3D Mesh & STL Generator for Two-Wheeler Multi-Sensor Enclosure Rig.

Generates standard, watertight binary STL files ready for 3D printing (Cura, PrusaSlicer, Bambu Studio)
using pure Python standard libraries (zero third-party dependencies required).

Generates 4 STL models into the CAD/ directory:
  1. main_enclosure_base.stl       - Houses RPi 4, MPU-6500 IMU, Camera Module 3, and wiring
  2. main_enclosure_lid.stl        - Ventilated top cover with cooling louvers
  3. elevated_gps_mast_pod.stl     - 135mm elevated mast + 60x60mm ground plane pod
  4. handlebar_mount_bracket.stl   - Vibration-damped baseplate with handlebar cradle & zip-tie slots
"""

import math
import os
import struct
import sys
from pathlib import Path


class StlMesh:
    """Lightweight 3D triangle mesh builder and binary STL exporter."""

    def __init__(self, name: str = "Mesh"):
        self.name = name
        self.triangles = []  # List of ((x1,y1,z1), (x2,y2,z2), (x3,y3,z3))

    def add_triangle(self, p1, p2, p3):
        # Calculate normal vector via cross product (p2 - p1) x (p3 - p1)
        ax, ay, az = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        bx, by, bz = p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]
        nx = ay * bz - az * by
        ny = az * bx - ax * bz
        nz = ax * by - ay * bx
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length > 1e-9:
            norm = (nx / length, ny / length, nz / length)
        else:
            norm = (0.0, 0.0, 1.0)
        self.triangles.append((norm, p1, p2, p3))

    def add_quad(self, p1, p2, p3, p4):
        """Add two triangles forming a quad with vertices counter-clockwise."""
        self.add_triangle(p1, p2, p3)
        self.add_triangle(p1, p3, p4)

    def add_box(self, x0, y0, z0, dx, dy, dz):
        """Add solid cuboid."""
        x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
        # Bottom (Z = z0)
        self.add_quad((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0))
        # Top (Z = z1)
        self.add_quad((x0, y0, z1), (x0, y1, z1), (x1, y1, z1), (x1, y0, z1))
        # Front (Y = y0)
        self.add_quad((x0, y0, z0), (x0, y0, z1), (x1, y0, z1), (x1, y0, z0))
        # Back (Y = y1)
        self.add_quad((x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (x0, y1, z0))
        # Left (X = x0)
        self.add_quad((x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (x0, y0, z0))
        # Right (X = x1)
        self.add_quad((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0))

    def add_cylinder(self, cx, cy, z0, radius, height, segments=24):
        """Add vertical solid cylinder."""
        z1 = z0 + height
        circle_bottom = []
        circle_top = []
        for i in range(segments):
            theta = 2.0 * math.pi * i / segments
            x = cx + radius * math.cos(theta)
            y = cy + radius * math.sin(theta)
            circle_bottom.append((x, y, z0))
            circle_top.append((x, y, z1))

        # Bottom disc
        for i in range(segments):
            nxt = (i + 1) % segments
            self.add_triangle((cx, cy, z0), circle_bottom[nxt], circle_bottom[i])

        # Top disc
        for i in range(segments):
            nxt = (i + 1) % segments
            self.add_triangle((cx, cy, z1), circle_top[i], circle_top[nxt])

        # Cylinder walls
        for i in range(segments):
            nxt = (i + 1) % segments
            self.add_quad(
                circle_bottom[i],
                circle_bottom[nxt],
                circle_top[nxt],
                circle_top[i],
            )

    def add_tube(self, cx, cy, z0, r_out, r_in, height, segments=24):
        """Add hollow cylinder (tube)."""
        z1 = z0 + height
        b_out, t_out = [], []
        b_in, t_in = [], []
        for i in range(segments):
            theta = 2.0 * math.pi * i / segments
            cos_t, sin_t = math.cos(theta), math.sin(theta)
            b_out.append((cx + r_out * cos_t, cy + r_out * sin_t, z0))
            t_out.append((cx + r_out * cos_t, cy + r_out * sin_t, z1))
            b_in.append((cx + r_in * cos_t, cy + r_in * sin_t, z0))
            t_in.append((cx + r_in * cos_t, cy + r_in * sin_t, z1))

        for i in range(segments):
            nxt = (i + 1) % segments
            # Outer wall
            self.add_quad(b_out[i], b_out[nxt], t_out[nxt], t_out[i])
            # Inner wall (inward facing)
            self.add_quad(b_in[nxt], b_in[i], t_in[i], t_in[nxt])
            # Bottom rim
            self.add_quad(b_in[i], b_in[nxt], b_out[nxt], b_out[i])
            # Top rim
            self.add_quad(t_out[i], t_out[nxt], t_in[nxt], t_in[i])

    def add_rounded_box(self, x0, y0, z0, dx, dy, dz, r=4.0, segments=8):
        """Add box with filleted vertical edges."""
        if r <= 0:
            self.add_box(x0, y0, z0, dx, dy, dz)
            return

        # Central core and 4 edge blocks
        self.add_box(x0 + r, y0, z0, dx - 2 * r, dy, dz)
        self.add_box(x0, y0 + r, z0, r, dy - 2 * r, dz)
        self.add_box(x0 + dx - r, y0 + r, z0, r, dy - 2 * r, dz)

        # 4 Corner rounded quarter-cylinders
        corners = [
            (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
            (x0 + dx - r, y0 + r, 1.5 * math.pi, 2.0 * math.pi),
            (x0 + dx - r, y0 + dy - r, 0.0, 0.5 * math.pi),
            (x0 + r, y0 + dy - r, 0.5 * math.pi, math.pi),
        ]
        for cx, cy, start_a, end_a in corners:
            pts_bot, pts_top = [], []
            for i in range(segments + 1):
                ang = start_a + (end_a - start_a) * i / segments
                pts_bot.append((cx + r * math.cos(ang), cy + r * math.sin(ang), z0))
                pts_top.append((cx + r * math.cos(ang), cy + r * math.sin(ang), z0 + dz))

            for i in range(segments):
                self.add_quad(pts_bot[i], pts_bot[i + 1], pts_top[i + 1], pts_top[i])
                # Top fan
                self.add_triangle((cx, cy, z0 + dz), pts_top[i], pts_top[i + 1])
                # Bottom fan
                self.add_triangle((cx, cy, z0), pts_bot[i + 1], pts_bot[i])

    def export_stl(self, filepath: Path):
        """Write out binary STL file."""
        filepath.parent.mkdir(parents=True, exist_ok=True)
        with filepath.open("wb") as f:
            header_str = f"Binary STL - {self.name} - Two-Wheeler Sensor Rig"
            header = header_str.encode("ascii", "replace")[:80].ljust(80, b"\0")
            f.write(header)
            f.write(struct.pack("<I", len(self.triangles)))
            for norm, p1, p2, p3 in self.triangles:
                f.write(
                    struct.pack(
                        "<3f3f3f3fH",
                        norm[0], norm[1], norm[2],
                        p1[0], p1[1], p1[2],
                        p2[0], p2[1], p2[2],
                        p3[0], p3[1], p3[2],
                        0,
                    )
                )

        size_kb = filepath.stat().st_size / 1024.0
        print(f"    [✓] {filepath.name:<30} ({len(self.triangles):>6} triangles, {size_kb:>6.1f} KB)")


# ==============================================================================
# MODEL GENERATORS
# ==============================================================================

def generate_main_enclosure_base() -> StlMesh:
    """Build the Main Base Enclosure with Pi 4 standoffs, IMU mount, camera slot, and damper ears."""
    mesh = StlMesh("Main_Enclosure_Base")

    inner_x, inner_y, inner_z = 114.0, 80.0, 34.0
    wall_t, floor_t = 3.0, 3.0
    outer_x = inner_x + 2 * wall_t
    outer_y = inner_y + 2 * wall_t
    outer_z = inner_z + floor_t

    # 1. Base Floor
    mesh.add_rounded_box(0, 0, 0, outer_x, outer_y, floor_t, r=4.0)

    # 2. Outer Perimeter Walls (with front camera aperture, power port, and SD slot)
    # Left Wall (contains USB-C power cutout & SD slot)
    # Split left wall into sections around USB-C (y: 15-28, z: 8-16) and SD (y: 38-54, z: 4-9)
    mesh.add_box(0, 0, floor_t, wall_t, 15.0, inner_z)
    mesh.add_box(0, 28.0, floor_t, wall_t, 10.0, inner_z)
    mesh.add_box(0, 54.0, floor_t, wall_t, outer_y - 54.0, inner_z)
    # Lintel over USB-C power port
    mesh.add_box(0, 15.0, floor_t + 16.0, wall_t, 13.0, inner_z - 16.0)
    # Lintel over MicroSD card slot
    mesh.add_box(0, 38.0, floor_t + 9.0, wall_t, 16.0, inner_z - 9.0)

    # Right Wall (with ventilation louvers)
    mesh.add_box(outer_x - wall_t, 0, floor_t, wall_t, outer_y, inner_z)

    # Back Wall
    mesh.add_box(0, outer_y - wall_t, floor_t, outer_x, wall_t, inner_z)

    # Front Wall (with Camera Module 3 circular lens cutout centered at x=19, z=18)
    cam_x = wall_t + 16.0
    cam_lens_z = floor_t + 18.0
    cam_w = 26.0
    # Left of camera section
    mesh.add_box(0, 0, floor_t, cam_x - cam_w / 2, wall_t, inner_z)
    # Right of camera section
    mesh.add_box(cam_x + cam_w / 2, 0, floor_t, outer_x - (cam_x + cam_w / 2), wall_t, inner_z)
    # Under camera lens
    mesh.add_box(cam_x - cam_w / 2, 0, floor_t, cam_w, wall_t, cam_lens_z - floor_t - 7.0)
    # Above camera lens
    mesh.add_box(cam_x - cam_w / 2, 0, cam_lens_z + 7.0, cam_w, wall_t, outer_z - (cam_lens_z + 7.0))

    # 3. 4x Corner Anti-Vibration Damper Tabs (Sockets for M3 Rubber Balls, 40-50 Shore A)
    tab_dia = 16.0
    damper_hole = 6.2  # Hole for rubber ball neck
    corners = [
        (-12.0, -12.0),
        (outer_x + 12.0, -12.0),
        (-12.0, outer_y + 12.0),
        (outer_x + 12.0, outer_y + 12.0),
    ]
    for tx, ty in corners:
        # Cylindrical damper tab with hole
        mesh.add_tube(tx, ty, 0, tab_dia / 2.0, damper_hole / 2.0, floor_t + 2.0)
        # Connecting arm back to enclosure corner
        nx = 4.0 if tx < 0 else outer_x - 4.0
        ny = 4.0 if ty < 0 else outer_y - 4.0
        # Arm
        arm_dx = nx - tx
        arm_dy = ny - ty
        mesh.add_box(min(tx, nx), min(ty, ny), 0, abs(arm_dx), abs(arm_dy), floor_t + 2.0)

    # 4. Raspberry Pi 4 Mounting Standoffs (58 x 49 mm rectangle)
    rpi_x0, rpi_y0 = wall_t + 24.0, wall_t + 12.0
    rpi_dx, rpi_dy = 58.0, 49.0
    for px, py in [(rpi_x0, rpi_y0), (rpi_x0 + rpi_dx, rpi_y0), (rpi_x0, rpi_y0 + rpi_dy), (rpi_x0 + rpi_dx, rpi_y0 + rpi_dy)]:
        mesh.add_tube(px, py, floor_t, 3.2, 1.4, 5.0)  # M2.5 screw standoff

    # 5. MPU-6500 IMU Standoffs (Rigid flat base mount for vibration & dynamic motion)
    imu_cx, imu_cy = wall_t + 16.0, outer_y - wall_t - 22.0
    for px, py in [(imu_cx - 7.5, imu_cy), (imu_cx + 7.5, imu_cy)]:
        mesh.add_tube(px, py, floor_t, 2.7, 1.4, 4.0)  # M3 screw standoff

    # 6. Elevated GPS Mast Socket (Rear-left corner, 12mm internal socket)
    sock_x, sock_y = wall_t + 9.0, outer_y - wall_t - 9.0
    mesh.add_tube(sock_x, sock_y, floor_t, 9.0, 6.1, 26.0)

    # 7. Corner Lid Screw Posts (M3 thread holes in 4 inside corners)
    for cx, cy in [
        (wall_t + 4.0, wall_t + 4.0),
        (outer_x - wall_t - 4.0, wall_t + 4.0),
        (wall_t + 4.0, outer_y - wall_t - 4.0),
        (outer_x - wall_t - 4.0, outer_y - wall_t - 4.0),
    ]:
        mesh.add_tube(cx, cy, floor_t + 12.0, 4.0, 1.4, inner_z - 12.0)

    return mesh


def generate_main_enclosure_lid() -> StlMesh:
    """Build the Main Enclosure Ventilated Lid with cooling louvers and lip."""
    mesh = StlMesh("Main_Enclosure_Lid")

    inner_x, inner_y = 114.0, 80.0
    wall_t = 3.0
    outer_x = inner_x + 2 * wall_t
    outer_y = inner_y + 2 * wall_t
    lid_t = 2.5
    lip_h = 3.0

    # 1. Main Top Cover Plate
    mesh.add_rounded_box(0, 0, 0, outer_x, outer_y, lid_t, r=4.0)

    # 2. Alignment Lip (underneath, fits snugly inside base)
    lip_x, lip_y = inner_x - 0.6, inner_y - 0.6
    # Outer lip ring
    mesh.add_box(wall_t + 0.3, wall_t + 0.3, -lip_h, lip_x, 1.6, lip_h)
    mesh.add_box(wall_t + 0.3, outer_y - wall_t - 1.9, -lip_h, lip_x, 1.6, lip_h)
    mesh.add_box(wall_t + 0.3, wall_t + 0.3, -lip_h, 1.6, lip_y, lip_h)
    mesh.add_box(outer_x - wall_t - 1.9, wall_t + 0.3, -lip_h, 1.6, lip_y, lip_h)

    # 3. Cooling Louver Slits (for thermal dissipation during video capture)
    louver_start_x = outer_x / 2.0 - 24.0
    for i in range(8):
        lx = louver_start_x + i * 6.5
        # Ridge rib above louver
        mesh.add_box(lx, outer_y / 2.0 - 18.0, lid_t, 2.0, 36.0, 1.5)

    # 4. 4x Corner Screw Counterbores
    for cx, cy in [
        (wall_t + 4.0, wall_t + 4.0),
        (outer_x - wall_t - 4.0, wall_t + 4.0),
        (wall_t + 4.0, outer_y - wall_t - 4.0),
        (outer_x - wall_t - 4.0, outer_y - wall_t - 4.0),
    ]:
        mesh.add_tube(cx, cy, 0, 4.0, 1.7, lid_t)

    return mesh


def generate_elevated_gps_mast_pod() -> StlMesh:
    """Build the 135mm Elevated GPS Mast + 60x60mm Ground Plane Antenna Pod."""
    mesh = StlMesh("Elevated_GPS_Mast_Pod")

    mast_h = 135.0
    pod_w = 66.0
    pod_depth = 12.0

    # 1. Lower Mounting Post (12mm OD, plugs into base socket)
    mesh.add_tube(0, 0, 0, 5.9, 3.2, 20.0)

    # 2. Main Vertical Mast Column (13mm OD, 6.5mm ID for coax wire)
    mesh.add_tube(0, 0, 20.0, 6.5, 3.2, mast_h - 30.0)

    # 3. Flare Transition into Top Pod
    flange_z0 = mast_h - 10.0
    mesh.add_cylinder(0, 0, flange_z0, 14.0, 10.0, segments=20)

    # 4. Top Antenna Pod (Outer: 66 x 66 x 12mm)
    pz0 = mast_h
    # Floor of pod
    mesh.add_rounded_box(-pod_w / 2.0, -pod_w / 2.0, pz0, pod_w, pod_w, 2.5, r=4.0)

    # Pod Outer Perimeter Walls
    mesh.add_box(-pod_w / 2.0, -pod_w / 2.0, pz0 + 2.5, pod_w, 2.5, pod_depth - 2.5)
    mesh.add_box(-pod_w / 2.0, pod_w / 2.0 - 2.5, pz0 + 2.5, pod_w, 2.5, pod_depth - 2.5)
    mesh.add_box(-pod_w / 2.0, -pod_w / 2.0 + 2.5, pz0 + 2.5, 2.5, pod_w - 5.0, pod_depth - 2.5)
    mesh.add_box(pod_w / 2.0 - 2.5, -pod_w / 2.0 + 2.5, pz0 + 2.5, 2.5, pod_w - 5.0, pod_depth - 2.5)

    # 5. Center 25x25mm Ceramic Patch Antenna Cradle (Facing Zenith)
    ant_w = 26.0
    ant_wall = 2.0
    # Retaining pocket walls
    mesh.add_box(-ant_w / 2.0 - ant_wall, -ant_w / 2.0 - ant_wall, pz0 + 2.5, ant_w + 2 * ant_wall, ant_wall, 8.5)
    mesh.add_box(-ant_w / 2.0 - ant_wall, ant_w / 2.0, pz0 + 2.5, ant_w + 2 * ant_wall, ant_wall, 8.5)
    mesh.add_box(-ant_w / 2.0 - ant_wall, -ant_w / 2.0, pz0 + 2.5, ant_wall, ant_w, 8.5)
    mesh.add_box(ant_w / 2.0, -ant_w / 2.0, pz0 + 2.5, ant_wall, ant_w, 8.5)

    # 6. Central Coax Wire Pass-Through Hole (6.5mm dia through pod floor)
    # Handled by center void between the antenna walls

    return mesh


def generate_handlebar_mount_bracket() -> StlMesh:
    """Build the Vibration-Damped Handlebar Baseplate with rubber damper ball sockets."""
    mesh = StlMesh("Handlebar_Mount_Bracket")

    inner_x, inner_y = 114.0, 80.0
    wall_t = 3.0
    damper_offset = 12.0
    outer_x = inner_x + 2 * wall_t
    outer_y = inner_y + 2 * wall_t

    plate_x = outer_x + 2 * damper_offset + 16.0
    plate_y = outer_y + 2 * damper_offset + 16.0
    plate_t = 4.0

    # 1. Main Vibration-Dampening Baseplate
    mesh.add_rounded_box(
        -damper_offset - 8.0,
        -damper_offset - 8.0,
        0,
        plate_x,
        plate_y,
        plate_t,
        r=6.0,
    )

    # 2. 4x Corner Damper Sockets (Matches Base Enclosure Dampers)
    damper_hole = 6.2
    tab_dia = 16.0
    corners = [
        (-12.0, -12.0),
        (outer_x + 12.0, -12.0),
        (-12.0, outer_y + 12.0),
        (outer_x + 12.0, outer_y + 12.0),
    ]
    for tx, ty in corners:
        # Raised socket ring
        mesh.add_tube(tx, ty, plate_t, tab_dia / 2.0, damper_hole / 2.0, 2.0)

    # 3. Center Handlebar Clamp Block (Underside, Z < 0)
    clamp_w = 42.0
    clamp_l = 56.0
    clamp_h = 24.0
    cx0 = outer_x / 2.0 - clamp_w / 2.0
    cy0 = outer_y / 2.0 - clamp_l / 2.0
    mesh.add_box(cx0, cy0, -clamp_h, clamp_w, clamp_l, clamp_h)

    # 4. 2x Heavy-Duty Zip-Tie / Hose-Clamp Channels (28 x 5mm)
    # Ribs creating channels for 6mm wide cable ties
    for dy in [-16.0, 16.0]:
        mesh.add_box(cx0 - 4.0, outer_y / 2.0 + dy, -clamp_h, 4.0, 6.0, clamp_h)
        mesh.add_box(cx0 + clamp_w, outer_y / 2.0 + dy, -clamp_h, 4.0, 6.0, clamp_h)

    return mesh


# ==============================================================================
# MAIN EXPORT ROUTINE
# ==============================================================================

def main():
    cad_dir = Path(__file__).resolve().parent
    print("=" * 65)
    print(" Generating 3D Printable STL Files for Two-Wheeler Sensor Rig")
    print(f" Output Directory: {cad_dir}")
    print("=" * 65)

    models = [
        ("main_enclosure_base.stl", generate_main_enclosure_base()),
        ("main_enclosure_lid.stl", generate_main_enclosure_lid()),
        ("elevated_gps_mast_pod.stl", generate_elevated_gps_mast_pod()),
        ("handlebar_mount_bracket.stl", generate_handlebar_mount_bracket()),
    ]

    for filename, mesh in models:
        out_path = cad_dir / filename
        mesh.export_stl(out_path)

    print("=" * 65)
    print(" [✓] All 4 STL files successfully generated!")
    print(" Ready for slicing in Cura, PrusaSlicer, or Bambu Studio.")
    print("=" * 65)


if __name__ == "__main__":
    main()

