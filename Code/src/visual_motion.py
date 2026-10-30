import cv2
import numpy as np


class VisualMotionAnalyzer:
    """
    Computes camera ego-motion and scene dynamics using optical flow
    and robust spatial statistics.
    
    Coordinate convention for forward-facing camera:
    - Yaw Left (vehicle turns left): scene shifts RIGHT -> dx > 0
    - Yaw Right (vehicle turns right): scene shifts LEFT -> dx < 0
    - Pitch Up (vehicle climbs bump ramp): scene shifts DOWN -> dy > 0
    - Pitch Down (vehicle drops after crest): scene shifts UP -> dy < 0
    """
    def __init__(self, target_width=480, target_height=270, hfov_deg=70.0):
        self.width = target_width
        self.height = target_height
        self.hfov_deg = hfov_deg
        # Focal length in pixels for target resolution
        self.fx = (self.width / 2.0) / np.tan(np.radians(self.hfov_deg / 2.0))
        
        # Region of interest masks
        # Background region: upper 55% excluding extreme margins
        self.bg_y_end = int(self.height * 0.55)
        # Road region: lower 45%
        self.road_y_start = int(self.height * 0.55)

    def preprocess(self, frame):
        """Resizes and converts frame to grayscale."""
        small = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        if len(small.shape) == 3:
            return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return small

    def compute_step(self, prev_gray, curr_gray, dt=0.1):
        """
        Computes motion metrics between two consecutive grayscale frames.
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

        # 1. Background flow (Ego-rotation proxy)
        bg_flow_x = flow_x[:self.bg_y_end, :]
        bg_flow_y = flow_y[:self.bg_y_end, :]
        bg_mag = flow_mag[:self.bg_y_end, :]

        # Median is highly resistant to independent moving objects (e.g. oncoming cars)
        dx_bg = float(np.median(bg_flow_x))
        dy_bg = float(np.median(bg_flow_y))
        median_bg_mag = float(np.median(bg_mag))

        # 2. Road region flow (Forward translation proxy)
        road_flow_x = flow_x[self.road_y_start:, :]
        road_flow_y = flow_y[self.road_y_start:, :]
        road_mag = flow_mag[self.road_y_start:, :]
        median_road_mag = float(np.median(road_mag))

        # 3. Angular velocity estimates
        # Scene shift dx = fx * tan(delta_yaw) ≈ fx * delta_yaw (in radians)
        # delta_yaw = atan2(dx, fx)
        yaw_delta_rad = np.arctan2(dx_bg, self.fx)
        yaw_delta_deg = float(np.degrees(yaw_delta_rad))
        yaw_rate_dps = yaw_delta_deg / dt

        pitch_delta_rad = np.arctan2(dy_bg, self.fx)
        pitch_delta_deg = float(np.degrees(pitch_delta_rad))
        pitch_rate_dps = pitch_delta_deg / dt

        # Stationary check
        # Both background and road motion must be below stationary threshold
        is_stationary = (median_bg_mag < 0.35) and (median_road_mag < 0.60)

        return {
            "dt": dt,
            "dx_bg": dx_bg,
            "dy_bg": dy_bg,
            "bg_mag": median_bg_mag,
            "road_mag": median_road_mag,
            "yaw_delta_deg": yaw_delta_deg,
            "yaw_rate_dps": yaw_rate_dps,
            "pitch_delta_deg": pitch_delta_deg,
            "pitch_rate_dps": pitch_rate_dps,
            "is_stationary": is_stationary
        }

