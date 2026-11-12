import cv2
import numpy as np


class VisualMotionAnalyzer:
    """
    Computes 3-axis camera ego-motion kinematics (Yaw, Pitch, Roll)
    and their dynamic time-derivatives (Accelerations, Jerks, Shock impulses)
    from video optical flow.

    Coordinate conventions for forward-facing vehicle dashcam:
    ----------------------------------------------------------
    - Yaw Rate (deg/s):
        * Turning LEFT  -> visual scene shifts RIGHT (dx > 0, yaw_rate > 0)
        * Turning RIGHT -> visual scene shifts LEFT  (dx < 0, yaw_rate < 0)
        * Symmetric left/right background flow cancellation eliminates
          forward-expansion bias that causes straight driving to drift as 'LEFT'.

    - Pitch Rate (deg/s):
        * Vehicle climbs ramp / bump front tire mounts -> scene shifts DOWN (dy > 0, pitch_rate > 0)
        * Vehicle crests and drops / descends bump -> scene shifts UP (dy < 0, pitch_rate < 0)

    - Roll Rate (deg/s):
        * Bike/vehicle banking and leaning into turn:
          differential vertical flow between right and left horizons (v_right - v_left).

    - Jerks (deg/s^2 or deg/s^3):
        * Pitch Jerk: rate of change of pitch rate (d/dt pitch_rate).
          Speed bumps produce a massive, sharp biphasic jerk spike (> 80 deg/s^2)
          with a sign flip within 0.15s - 0.45s.
        * Yaw Jerk: rate of change of yaw rate (d/dt yaw_rate).
          Real corner turns begin with an active steering jerk (> 8 deg/s^2),
          while straight-road curves have near-zero jerk (< 3 deg/s^2).
    """

    def __init__(self, target_width=480, target_height=270, hfov_deg=70.0):
        self.width = target_width
        self.height = target_height
        self.hfov_deg = hfov_deg
        # Focal length in pixels for target resolution
        self.fx = (self.width / 2.0) / np.tan(np.radians(self.hfov_deg / 2.0))
        self.fy = self.fx  # square pixel assumption

        # Region of interest coordinates
        # Background region: upper 55%
        self.bg_y_end = int(self.height * 0.55)
        # Left quadrant for symmetric cancellation (x: 5% to 40%)
        self.x_left_start = int(self.width * 0.05)
        self.x_left_end = int(self.width * 0.40)
        # Right quadrant for symmetric cancellation (x: 60% to 95%)
        self.x_right_start = int(self.width * 0.60)
        self.x_right_end = int(self.width * 0.95)
        # Horizontal baseline between left and right quadrant centers (pixels)
        self.baseline_x = (self.x_right_start + self.x_right_end) / 2.0 - (self.x_left_start + self.x_left_end) / 2.0

        # Road region: lower 45% (central x: 20% to 80%)
        self.road_y_start = int(self.height * 0.55)
        self.road_x_start = int(self.width * 0.20)
        self.road_x_end = int(self.width * 0.80)

        # State memory for computing accelerations and jerks
        self.prev_yaw_rate = None
        self.prev_pitch_rate = None
        self.prev_roll_rate = None
        self.prev_dy_bg = None

        self.prev_yaw_accel = 0.0
        self.prev_pitch_accel = 0.0

    def preprocess(self, frame):
        """Resizes and converts frame to grayscale."""
        small = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        if len(small.shape) == 3:
            return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return small

    def compute_step(self, prev_gray, curr_gray, dt=0.1):
        """
        Computes multi-axis kinematics and jerks between consecutive frames.
        """
        if dt <= 0:
            dt = 0.001

        flow = cv2.calcOpticalFlowFarneback(
            prev_gray, curr_gray, None,
            pyr_scale=0.5, levels=3, winsize=15,
            iterations=3, poly_n=5, poly_sigma=1.2, flags=0
        )

        flow_x = flow[..., 0]
        flow_y = flow[..., 1]
        flow_mag = np.sqrt(flow_x**2 + flow_y**2)

        # 1. Background flow regions
        bg_flow_x = flow_x[:self.bg_y_end, :]
        bg_flow_y = flow_y[:self.bg_y_end, :]
        bg_mag_region = flow_mag[:self.bg_y_end, :]
        median_bg_mag = float(np.median(bg_mag_region))

        # Left and Right quadrant flows (upper half)
        left_flow_x = flow_x[:self.bg_y_end, self.x_left_start:self.x_left_end]
        left_flow_y = flow_y[:self.bg_y_end, self.x_left_start:self.x_left_end]
        right_flow_x = flow_x[:self.bg_y_end, self.x_right_start:self.x_right_end]
        right_flow_y = flow_y[:self.bg_y_end, self.x_right_start:self.x_right_end]

        dx_left = float(np.median(left_flow_x)) if left_flow_x.size > 0 else 0.0
        dx_right = float(np.median(right_flow_x)) if right_flow_x.size > 0 else 0.0
        dy_left = float(np.median(left_flow_y)) if left_flow_y.size > 0 else 0.0
        dy_right = float(np.median(right_flow_y)) if right_flow_y.size > 0 else 0.0

        # Overall background vertical shift (pitch proxy)
        dy_bg = float(np.median(bg_flow_y))

        # 2. Symmetric Yaw estimation:
        # In forward motion: left flow expands left (dx_left < 0) and right flow expands right (dx_right > 0).
        # When vehicle turns: both left and right shift in the same direction!
        # Taking (dx_left + dx_right) / 2 cancels the forward expansion completely!
        dx_symmetric = (dx_left + dx_right) / 2.0
        dx_raw = float(np.median(bg_flow_x))

        # If vehicle is turning rapidly, use weighted combination; otherwise symmetric dominates
        turn_prominence = min(1.0, abs(dx_symmetric) / 1.5)
        dx_bg = (1.0 - 0.2 * turn_prominence) * dx_symmetric + (0.2 * turn_prominence) * dx_raw

        # 3. Road region flow (Forward translation / surge proxy)
        road_flow_x = flow_x[self.road_y_start:, self.road_x_start:self.road_x_end]
        road_flow_y = flow_y[self.road_y_start:, self.road_x_start:self.road_x_end]
        road_mag_region = flow_mag[self.road_y_start:, self.road_x_start:self.road_x_end]
        median_road_mag = float(np.median(road_mag_region)) if road_mag_region.size > 0 else 0.0
        dy_road = float(np.median(road_flow_y)) if road_flow_y.size > 0 else 0.0

        # Expansion / surge divergence: rightward flow on right minus leftward flow on left
        expansion_rate = dx_right - dx_left

        # 4. Angular velocity estimates (Axes)
        # Yaw: horizontal scene rotation
        yaw_delta_rad = np.arctan2(dx_bg, self.fx)
        yaw_delta_deg = float(np.degrees(yaw_delta_rad))
        yaw_rate_dps = yaw_delta_deg / dt

        # Pitch: vertical scene tilt
        pitch_delta_rad = np.arctan2(dy_bg, self.fy)
        pitch_delta_deg = float(np.degrees(pitch_delta_rad))
        pitch_rate_dps = pitch_delta_deg / dt

        # Roll: differential vertical flow between right and left horizons
        v_diff = dy_right - dy_left
        roll_delta_rad = np.arctan2(v_diff, self.baseline_x)
        roll_delta_deg = float(np.degrees(roll_delta_rad))
        roll_rate_dps = roll_delta_deg / dt

        # 5. Jerks and Accelerations (Time-derivatives of axes)
        if self.prev_yaw_rate is None:
            yaw_accel_dps2 = 0.0
            yaw_jerk_dps3 = 0.0
            pitch_accel_dps2 = 0.0
            pitch_jerk_dps3 = 0.0
            roll_accel_dps2 = 0.0
            dy_jerk = 0.0
        else:
            yaw_accel_dps2 = (yaw_rate_dps - self.prev_yaw_rate) / dt
            yaw_jerk_dps3 = (yaw_accel_dps2 - self.prev_yaw_accel) / dt

            pitch_accel_dps2 = (pitch_rate_dps - self.prev_pitch_rate) / dt
            pitch_jerk_dps3 = (pitch_accel_dps2 - self.prev_pitch_accel) / dt

            roll_accel_dps2 = (roll_rate_dps - self.prev_roll_rate) / dt

            dy_vel = (dy_bg - self.prev_dy_bg) / dt
            dy_jerk = dy_vel / dt

        # Update historical state
        self.prev_yaw_rate = yaw_rate_dps
        self.prev_pitch_rate = pitch_rate_dps
        self.prev_roll_rate = roll_rate_dps
        self.prev_dy_bg = dy_bg
        self.prev_yaw_accel = yaw_accel_dps2
        self.prev_pitch_accel = pitch_accel_dps2

        # 6. Stationary check across all axes
        # True stop: scene is still across background, road, yaw, and pitch
        is_stationary = (
            (median_bg_mag < 0.40 and median_road_mag < 0.65 and abs(yaw_rate_dps) < 3.0 and abs(pitch_rate_dps) < 3.5)
            or (median_bg_mag < 0.22 and abs(yaw_rate_dps) < 2.0)
        )

        return {
            "dt": dt,
            "dx_bg": dx_bg,
            "dy_bg": dy_bg,
            "dx_left": dx_left,
            "dx_right": dx_right,
            "dy_left": dy_left,
            "dy_right": dy_right,
            "bg_mag": median_bg_mag,
            "road_mag": median_road_mag,
            "dy_road": dy_road,
            "expansion_rate": expansion_rate,
            # Axes angular velocities (deg/s)
            "yaw_delta_deg": yaw_delta_deg,
            "yaw_rate_dps": yaw_rate_dps,
            "pitch_delta_deg": pitch_delta_deg,
            "pitch_rate_dps": pitch_rate_dps,
            "roll_delta_deg": roll_delta_deg,
            "roll_rate_dps": roll_rate_dps,
            # Dynamic jerks and accelerations
            "yaw_accel_dps2": yaw_accel_dps2,
            "yaw_jerk_dps3": yaw_jerk_dps3,
            "pitch_accel_dps2": pitch_accel_dps2,
            "pitch_jerk_dps3": pitch_jerk_dps3,
            "roll_accel_dps2": roll_accel_dps2,
            "dy_jerk": dy_jerk,
            "is_stationary": is_stationary
        }
