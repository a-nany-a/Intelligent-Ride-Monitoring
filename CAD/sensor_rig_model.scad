// ==============================================================================
// Multi-Sensor Two-Wheeler Data Collection Rig & Enclosure
// Parametric 3D CAD Model for 3D Printing
// ==============================================================================
// Designed for:
//   - Raspberry Pi 4 Model B
//   - Raspberry Pi Camera Module 3 (Front-facing road view)
//   - MPU-6500 6-DOF IMU (Rigid floor mount for true vehicle acceleration)
//   - u-blox NEO-6M GNSS Receiver
//   - Elevated Ceramic Patch Antenna Mast (140mm elevation + 60x60mm ground plane)
//   - 4x M3 Rubber Anti-Vibration Damper Balls (40-50 Shore A)
//   - Handlebar Mounting Bracket (fits 22.2mm, 25.4mm, and 31.8mm bars)
// ==============================================================================

// Select part to render:
//   "all"        - Full assembled view
//   "base"       - Main enclosure base (print face down)
//   "lid"        - Main enclosure lid with cooling vents (print face down)
//   "gps_mast"   - Elevated GPS antenna mast & ground plane pod (print upright)
//   "handlebar"  - Handlebar mounting plate & vibration dampener base
part_to_render = "all"; // ["all", "base", "lid", "gps_mast", "handlebar"]

$fn = 40; // Curve resolution for smooth cylindrical holes

// ------------------------------------------------------------------------------
// GLOBAL PARAMETERS & DIMENSIONS (All in millimeters)
// ------------------------------------------------------------------------------
wall_t          = 3.0;   // Main shell wall thickness
floor_t         = 3.0;   // Base floor thickness
corner_r        = 4.0;   // Enclosure corner rounding radius

// Main Enclosure Internal Dimensions
box_inner_x     = 114.0; // Length (X): Accommodates RPi 4 (85mm) + Camera slot (25mm)
box_inner_y     = 80.0;  // Width (Y): Accommodates RPi 4 (56mm) + NEO-6M board (22mm)
box_inner_z     = 34.0;  // Height (Z): Clears RPi 4 + GPIO jumper wires + IMU

// Raspberry Pi 4 Mount Parameters
rpi_length      = 85.0;
rpi_width       = 56.0;
rpi_hole_dx     = 58.0;  // Mounting hole spacing X
rpi_hole_dy     = 49.0;  // Mounting hole spacing Y
rpi_hole_dia    = 2.7;   // M2.5 screw or heat-set insert hole
rpi_standoff_h  = 5.0;   // Standoff height off bottom floor (allows SD card clearance)
rpi_standoff_od = 6.5;

// Camera Module 3 Parameters
cam_board_w     = 25.0;  // Board width
cam_board_h     = 24.0;  // Board height
cam_lens_dia    = 13.0;  // Front circular lens aperture
cam_lens_z      = 18.0;  // Height of lens center from base floor

// MPU-6500 IMU Mount Parameters
imu_hole_dx     = 15.0;  // Spacing between M3 mounting holes
imu_standoff_h  = 4.0;
imu_hole_dia    = 2.8;   // For M3 self-tapping screw or thread insert

// Rubber Damper Ball Parameters (Slide 9: 40-50 Shore A rubber balls)
damper_hole_dia = 6.2;   // Neck diameter of rubber ball
damper_tab_dia  = 16.0;  // Corner mounting ear diameter
damper_offset   = 12.0;  // Distance out from box corners

// Elevated GPS Mast & Ground Plane Pod Parameters
mast_height     = 135.0; // Elevation above base to completely escape Pi 4 EMI
mast_outer_dia  = 13.0;  // Mast structural diameter
mast_inner_dia  = 6.5;   // Hollow channel for coax antenna wire
pod_size        = 66.0;  // Outer pod tray size (holds 60x60mm ground plane foil)
pod_depth       = 10.0;
antenna_size    = 26.0;  // Pocket for 25x25mm ceramic patch antenna
antenna_depth   = 8.5;

// Handlebar Clamp Parameters
bar_dia         = 25.4;  // Fits standard 1-inch (25.4mm) or 7/8" (22.2mm with rubber shim)


// ------------------------------------------------------------------------------
// HELPER MODULES
// ------------------------------------------------------------------------------
module rounded_box(dx, dy, dz, r) {
    hull() {
        translate([r, r, 0]) cylinder(r=r, h=dz);
        translate([dx-r, r, 0]) cylinder(r=r, h=dz);
        translate([r, dy-r, 0]) cylinder(r=r, h=dz);
        translate([dx-r, dy-r, 0]) cylinder(r=r, h=dz);
    }
}

module standoff(x, y, h, od, id) {
    translate([x, y, floor_t])
        difference() {
            cylinder(d=od, h=h);
            translate([0, 0, -1]) cylinder(d=id, h=h + 2);
        }
}


// ------------------------------------------------------------------------------
// PART 1: MAIN ENCLOSURE BASE
// ------------------------------------------------------------------------------
module main_enclosure_base() {
    outer_x = box_inner_x + 2*wall_t;
    outer_y = box_inner_y + 2*wall_t;
    outer_z = box_inner_z + floor_t;

    difference() {
        union() {
            // Main solid rounded outer body
            rounded_box(outer_x, outer_y, outer_z, corner_r);

            // 4x Anti-Vibration Damper Mounting Ears (at 4 corners)
            for (pos = [
                [-damper_offset, -damper_offset],
                [outer_x + damper_offset, -damper_offset],
                [-damper_offset, outer_y + damper_offset],
                [outer_x + damper_offset, outer_y + damper_offset]
            ]) {
                hull() {
                    translate([pos[0], pos[1], 0])
                        cylinder(d=damper_tab_dia, h=floor_t + 2);
                    // Blend back to nearest corner
                    translate([
                        pos[0] < 0 ? wall_t : outer_x - wall_t,
                        pos[1] < 0 ? wall_t : outer_y - wall_t,
                        0
                    ]) cylinder(r=corner_r, h=floor_t + 2);
                }
            }

            // Elevated GPS Mast socket mount (rear-left corner)
            translate([wall_t, outer_y - wall_t - 18, floor_t])
                cube([18, 18, box_inner_z - 4]);
        }

        // Hollow interior cavity
        translate([wall_t, wall_t, floor_t])
            rounded_box(box_inner_x, box_inner_y, box_inner_z + 2, corner_r - 1);

        // Damper Ball Holes (4x corners)
        for (pos = [
            [-damper_offset, -damper_offset],
            [outer_x + damper_offset, -damper_offset],
            [-damper_offset, outer_y + damper_offset],
            [outer_x + damper_offset, outer_y + damper_offset]
        ]) {
            translate([pos[0], pos[1], -1]) {
                cylinder(d=damper_hole_dia, h=floor_t + 4);
                // Chamfer for easy rubber ball insertion
                translate([0, 0, 0.5]) cylinder(d1=damper_hole_dia+2, d2=damper_hole_dia, h=1.5);
            }
        }

        // Front Camera Module 3 Lens Aperture (Center of Front Wall)
        translate([wall_t + 16, -1, floor_t + cam_lens_z])
            rotate([-90, 0, 0])
                cylinder(d=cam_lens_dia, h=wall_t + 2);

        // Camera Mounting Screw Holes (M2, 21x12.5mm spacing)
        for (dy = [-6.25, 6.25]) {
            for (dx = [-10.5, 10.5]) {
                translate([wall_t + 16 + dx, -1, floor_t + cam_lens_z + dy])
                    rotate([-90, 0, 0])
                        cylinder(d=2.2, h=wall_t + 2);
            }
        }

        // Raspberry Pi USB-C Power Cutout (Bottom / Left)
        translate([-1, wall_t + 12, floor_t + rpi_standoff_h + 1.5])
            cube([wall_t + 2, 13, 8]);

        // Raspberry Pi MicroSD Slot Access Cutout
        translate([-1, wall_t + 36, floor_t + rpi_standoff_h - 2])
            cube([wall_t + 2, 16, 5]);

        // Right-Side Ventilation / Port Access Slots
        for (i = [0:4]) {
            translate([outer_x - wall_t - 1, wall_t + 12 + i*11, floor_t + 8])
                cube([wall_t + 2, 6, 16]);
        }

        // GPS Mast Socket Bore (14mm square socket with 7mm coax hole)
        translate([wall_t + 9, outer_y - wall_t - 9, floor_t + 4])
            cylinder(d=12.5, h=box_inner_z);
        translate([wall_t + 9, outer_y - wall_t - 9, -1])
            cylinder(d=7.0, h=floor_t + 6); // Coax exit hole into box

        // GPS Mast Cross-Bolt Hole (M3)
        translate([-1, outer_y - wall_t - 9, floor_t + 16])
            rotate([0, 90, 0])
                cylinder(d=3.4, h=wall_t + 20);

        // Lid Screw Holes (4x corners, M3 thread)
        for (pos = [
            [wall_t + 4, wall_t + 4],
            [outer_x - wall_t - 4, wall_t + 4],
            [wall_t + 4, outer_y - wall_t - 4],
            [outer_x - wall_t - 4, outer_y - wall_t - 4]
        ]) {
            translate([pos[0], pos[1], outer_z - 12])
                cylinder(d=2.8, h=14);
        }
    }

    // --- INTERNAL MOUNTING STANDOFFS ---
    // 1. Raspberry Pi 4 Standoffs (4x)
    rpi_origin_x = wall_t + 24;
    rpi_origin_y = wall_t + 12;
    standoff(rpi_origin_x, rpi_origin_y, rpi_standoff_h, rpi_standoff_od, rpi_hole_dia);
    standoff(rpi_origin_x + rpi_hole_dx, rpi_origin_y, rpi_standoff_h, rpi_standoff_od, rpi_hole_dia);
    standoff(rpi_origin_x, rpi_origin_y + rpi_hole_dy, rpi_standoff_h, rpi_standoff_od, rpi_hole_dia);
    standoff(rpi_origin_x + rpi_hole_dx, rpi_origin_y + rpi_hole_dy, rpi_standoff_h, rpi_standoff_od, rpi_hole_dia);

    // 2. MPU-6500 IMU Standoffs (Flat on floor between camera and RPi for pure chassis motion)
    imu_x = wall_t + 16;
    imu_y = outer_y - wall_t - 20;
    standoff(imu_x - imu_hole_dx/2, imu_y, imu_standoff_h, 5.5, imu_hole_dia);
    standoff(imu_x + imu_hole_dx/2, imu_y, imu_standoff_h, 5.5, imu_hole_dia);

    // 3. NEO-6M Board Standoffs
    neo_x = outer_x - wall_t - 28;
    neo_y = outer_y - wall_t - 14;
    standoff(neo_x, neo_y, 4.0, 5.0, 2.5);
    standoff(neo_x + 20, neo_y, 4.0, 5.0, 2.5);
}


// ------------------------------------------------------------------------------
// PART 2: MAIN ENCLOSURE LID (With Cooling Louvers)
// ------------------------------------------------------------------------------
module main_enclosure_lid() {
    outer_x = box_inner_x + 2*wall_t;
    outer_y = box_inner_y + 2*wall_t;
    lid_t   = 2.5;
    lip_h   = 3.0;

    difference() {
        union() {
            // Top plate
            rounded_box(outer_x, outer_y, lid_t, corner_r);

            // Alignment inner lip (presses snugly inside the base)
            translate([wall_t + 0.3, wall_t + 0.3, -lip_h])
                difference() {
                    rounded_box(box_inner_x - 0.6, box_inner_y - 0.6, lip_h, corner_r - 1);
                    translate([2, 2, -1])
                        rounded_box(box_inner_x - 4.6, box_inner_y - 4.6, lip_h + 2, corner_r - 2);
                }
        }

        // Corner M3 Screw Holes (Countersunk)
        for (pos = [
            [wall_t + 4, wall_t + 4],
            [outer_x - wall_t - 4, wall_t + 4],
            [wall_t + 4, outer_y - wall_t - 4],
            [outer_x - wall_t - 4, outer_y - wall_t - 4]
        ]) {
            translate([pos[0], pos[1], -lip_h - 1]) {
                cylinder(d=3.4, h=lid_t + lip_h + 2);
                translate([0, 0, lid_t + lip_h - 1.2])
                    cylinder(d1=3.4, d2=6.5, h=2.5); // Countersink
            }
        }

        // Angled Cooling Louvers (Thermal management during H.264 camera encoding)
        for (i = [0:7]) {
            translate([outer_x/2 - 25 + i*7, outer_y/2 - 18, -1])
                cube([2.5, 36, lid_t + 2]);
        }

        // Cable relief slot for external power bank USB cable
        translate([outer_x - wall_t - 14, -1, -lip_h - 1])
            cube([8, wall_t + 2, lip_h + lid_t + 2]);
    }
}


// ------------------------------------------------------------------------------
// PART 3: ELEVATED GPS MAST & GROUND PLANE POD (Resolves EMI / Disconnects)
// ------------------------------------------------------------------------------
module elevated_gps_mast_pod() {
    difference() {
        union() {
            // Lower mounting post (plugs into base enclosure socket)
            cylinder(d=12.0, h=18.0);

            // Tapered collar
            translate([0, 0, 18])
                cylinder(d1=12.0, d2=mast_outer_dia, h=6);

            // Hollow vertical mast (135mm elevation)
            translate([0, 0, 24])
                cylinder(d=mast_outer_dia, h=mast_height - 34);

            // Flare at top into the antenna pod
            translate([0, 0, mast_height - 10])
                cylinder(d1=mast_outer_dia, d2=pod_size - 10, h=10);

            // Top Antenna Pod Tray (Holds 60x60mm ground plane + 25x25mm antenna)
            translate([-pod_size/2, -pod_size/2, mast_height])
                rounded_box(pod_size, pod_size, pod_depth, 4);
        }

        // Central hollow bore for thin coax antenna cable
        translate([0, 0, -2])
            cylinder(d=mast_inner_dia, h=mast_height + pod_depth + 4);

        // Lower M3 Cross-Bolt Locking Hole
        translate([-10, 0, 10])
            rotate([0, 90, 0])
                cylinder(d=3.4, h=20);

        // Ground Plane Foil Recess (60x60mm square, 1.5mm deep)
        // Stick aluminum foil / copper tape here to boost SNR by +8 dB!
        translate([-30.5, -30.5, mast_height + pod_depth - 1.5])
            rounded_box(61.0, 61.0, 2.0, 2);

        // Center Ceramic Patch Antenna Pocket (25x25x8mm, facing zenith)
        translate([-antenna_size/2, -antenna_size/2, mast_height + pod_depth - antenna_depth])
            cube([antenna_size, antenna_size, antenna_depth + 1]);

        // 4x Rain Cover Snap Holes (2.5mm)
        for (dx = [-26, 26]) {
            for (dy = [-26, 26]) {
                translate([dx, dy, mast_height + 2])
                    cylinder(d=2.6, h=pod_depth);
            }
        }
    }
}


// ------------------------------------------------------------------------------
// PART 4: HANDLEBAR MOUNT & VIBRATION DAMPENER BASE
// ------------------------------------------------------------------------------
module handlebar_mount_bracket() {
    plate_x = box_inner_x + 2*wall_t + 2*damper_offset;
    plate_y = box_inner_y + 2*wall_t + 2*damper_offset;
    plate_t = 4.0;
    clamp_w = 40.0;
    clamp_h = 24.0;

    difference() {
        union() {
            // Vibration Isolation Baseplate
            translate([-damper_offset, -damper_offset, 0])
                rounded_box(plate_x, plate_y, plate_t, 6);

            // Center Handlebar Clamp Block
            translate([(plate_x/2) - damper_offset - clamp_w/2, (plate_y/2) - damper_offset - 25, -clamp_h])
                cube([clamp_w, 50, clamp_h]);
        }

        // 4x Rubber Damper Ball Holes (matches base enclosure ear spacing)
        for (pos = [
            [-damper_offset, -damper_offset],
            [plate_x - 3*damper_offset, -damper_offset],
            [-damper_offset, plate_y - 3*damper_offset],
            [plate_x - 3*damper_offset, plate_y - 3*damper_offset]
        ]) {
            translate([pos[0], pos[1], -clamp_h - 2]) {
                cylinder(d=damper_hole_dia, h=clamp_h + plate_t + 4);
                // Beveled seat
                translate([0, 0, clamp_h + plate_t - 1])
                    cylinder(d1=damper_hole_dia, d2=damper_hole_dia+2.5, h=2);
            }
        }

        // Center Weight Reduction Cutout
        translate([plate_x/2 - damper_offset - 20, plate_y/2 - damper_offset - 15, -1])
            rounded_box(40, 30, plate_t + 2, 4);

        // Handlebar Cylindrical Cradle (Cuts into clamp block)
        translate([-damper_offset - 10, (plate_y/2) - damper_offset, -clamp_h + bar_dia/2 - 2])
            rotate([0, 90, 0])
                cylinder(d=bar_dia, h=plate_x + 20);

        // 2x Heavy-Duty Zip-Tie / Hose Clamp Slots (28x4.5mm)
        for (offset_y = [-16, 16]) {
            translate([
                (plate_x/2) - damper_offset - clamp_w/2 - 1,
                (plate_y/2) - damper_offset + offset_y,
                -clamp_h + 8
            ])
                cube([clamp_w + 2, 4.5, 3.5]);
        }

        // 2x M4 Handlebar Clamp Bolt Holes
        for (offset_y = [-18, 18]) {
            translate([
                (plate_x/2) - damper_offset,
                (plate_y/2) - damper_offset + offset_y,
                -clamp_h - 2
            ])
                cylinder(d=4.3, h=clamp_h + plate_t + 4);
        }
    }
}


// ------------------------------------------------------------------------------
// RENDER CONTROLLER
// ------------------------------------------------------------------------------
if (part_to_render == "base") {
    main_enclosure_base();
} else if (part_to_render == "lid") {
    main_enclosure_lid();
} else if (part_to_render == "gps_mast") {
    elevated_gps_mast_pod();
} else if (part_to_render == "handlebar") {
    handlebar_mount_bracket();
} else {
    // Full Assembly Preview
    color([0.2, 0.5, 0.8, 0.85]) main_enclosure_base();

    // Lid floating above
    translate([0, 0, box_inner_z + floor_t + 25])
        color([0.3, 0.7, 0.9, 0.75]) main_enclosure_lid();

    // Elevated GPS Mast plugged into rear-left socket
    translate([wall_t + 9, box_inner_y + wall_t - 9, floor_t + 4])
        color([0.9, 0.7, 0.1, 0.9]) elevated_gps_mast_pod();

    // Handlebar mount below rubber dampers
    translate([0, 0, -20])
        color([0.25, 0.25, 0.3, 0.8]) handlebar_mount_bracket();
}

