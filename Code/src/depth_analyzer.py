"""
depth_analyzer.py
-----------------
Monocular depth estimation and depth-based road-surface analysis.

Two operational modes
---------------------
1. MiDaS mode (preferred when network/weights are available):
   Uses Intel's MiDaS DPT-Small model loaded via torch.hub.
   Produces dense, metric-relative depth maps per frame.

2. Optical-Flow Divergence mode (offline fallback, always available):
   The divergence of the dense optical flow field encodes relative depth:
     - Positive divergence (flow expanding outward) = object is APPROACHING.
     - Negative divergence (flow converging inward) = object is RECEDING.
   This gives a physically grounded depth proxy without any neural network.
"""

import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# MiDaS loader (loads once, cached globally)
# ---------------------------------------------------------------------------
_midas_model = None
_midas_transform = None
_midas_device = None


def _try_load_midas():
    """Attempt to load the MiDaS DPT-Small model from torch.hub cache.
    Returns True on success, False if unavailable."""
    global _midas_model, _midas_transform, _midas_device
    if _midas_model is not None:
        return True
    try:
        import torch
        device = torch.device("cpu")
        model = torch.hub.load(
            "intel-isl/MiDaS", "DPT_Small",
            trust_repo=True, skip_validation=True, force_reload=False
        )
        model.to(device).eval()
        transforms = torch.hub.load("intel-isl/MiDaS", "transforms", trust_repo=True)
        transform = transforms.small_transform
        _midas_model = model
        _midas_transform = transform
        _midas_device = device
        logger.info("MiDaS DPT-Small loaded successfully.")
        return True
    except Exception as e:
        logger.info(f"MiDaS unavailable ({e}); using optical-flow depth proxy.")
        return False


# ---------------------------------------------------------------------------
class DepthAnalyzer:
    """
    Computes per-frame depth maps and road-surface depth statistics.

    For riding quality, we care about three depth-derived metrics:
      1. road_depth_mean   - Average relative depth of road surface ahead.
                             Deeper = more distant / flatter road surface.
      2. road_depth_std    - Spatial variation in road depth.
                             High std = rough or uneven road texture.
      3. forward_clearance - Minimum depth in the central forward zone.
                             Low value = obstacle close to the vehicle.
    """

    def __init__(
        self,
        use_midas=True,                # Try MiDaS first; fall back to flow-proxy
        road_y_frac=(0.50, 0.85),      # Vertical region of road surface (fraction of frame height)
        center_x_frac=(0.35, 0.65),    # Central horizontal zone for forward clearance
        flow_target_width=480,
        flow_target_height=270,
    ):
        self.road_y_frac = road_y_frac
        self.center_x_frac = center_x_frac
        self.flow_w = flow_target_width
        self.flow_h = flow_target_height

        # Try to load MiDaS
        self.use_midas = use_midas and _try_load_midas()

    # ------------------------------------------------------------------
    def compute_depth(self, frame, prev_gray=None, curr_gray=None, flow=None):
        """
        Compute a relative depth map for the given BGR frame.

        Parameters
        ----------
        frame       : BGR numpy array (original resolution)
        prev_gray   : previous grayscale frame (small resolution) - for flow proxy
        curr_gray   : current  grayscale frame (small resolution) - for flow proxy
        flow        : pre-computed optical flow (H, W, 2)         - for flow proxy

        Returns
        -------
        depth_map   : (H, W) float32 array, values ~0–1, higher = farther.
        metrics     : dict with road_depth_mean, road_depth_std, forward_clearance
        """
        if self.use_midas:
            depth_map = self._midas_depth(frame)
        else:
            depth_map = self._flow_depth(prev_gray, curr_gray, flow, frame.shape[:2])

        metrics = self._extract_metrics(depth_map)
        return depth_map, metrics

    # ------------------------------------------------------------------
    def _midas_depth(self, frame):
        """Dense depth from MiDaS DPT-Small."""
        import torch
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        input_tensor = _midas_transform(rgb).to(_midas_device)
        with torch.no_grad():
            prediction = _midas_model(input_tensor)
            prediction = torch.nn.functional.interpolate(
                prediction.unsqueeze(1),
                size=frame.shape[:2],
                mode="bicubic",
                align_corners=False,
            ).squeeze()
        depth = prediction.cpu().numpy().astype(np.float32)
        # Normalize to [0, 1] — MiDaS output is inverse depth (larger = closer)
        # We invert so that 1.0 = far, 0.0 = near
        d_min, d_max = depth.min(), depth.max()
        if d_max > d_min:
            depth = 1.0 - (depth - d_min) / (d_max - d_min)
        return depth

    # ------------------------------------------------------------------
    def _flow_depth(self, prev_gray, curr_gray, flow, out_shape):
        """
        Optical-flow divergence depth proxy.

        Physical basis:
          In a forward-moving camera, the optical flow field diverges from a
          'focus of expansion' (FOE) point, typically near the image centre.
          The magnitude of divergence at each pixel is inversely proportional
          to scene depth: nearby objects have high divergence, far objects low.

          div(flow) = ∂u/∂x + ∂v/∂y

          We compute |div|, smooth it, and invert: high value → far (deep).
        """
        H, W = out_shape

        if flow is None:
            if prev_gray is None or curr_gray is None:
                # No information: return flat mid-range map
                return np.full((H, W), 0.5, dtype=np.float32)

            # Compute flow at reduced resolution
            small_prev = cv2.resize(prev_gray, (self.flow_w, self.flow_h))
            small_curr = cv2.resize(curr_gray, (self.flow_w, self.flow_h))
            flow = cv2.calcOpticalFlowFarneback(
                small_prev, small_curr, None,
                pyr_scale=0.5, levels=3, winsize=15,
                iterations=3, poly_n=5, poly_sigma=1.2, flags=0,
            )

        # Compute divergence of flow field
        u = flow[..., 0].astype(np.float32)
        v = flow[..., 1].astype(np.float32)
        du_dx = cv2.Sobel(u, cv2.CV_32F, 1, 0, ksize=3)
        dv_dy = cv2.Sobel(v, cv2.CV_32F, 0, 1, ksize=3)
        divergence = du_dx + dv_dy

        # Smooth and normalise
        div_abs = np.abs(divergence)
        div_abs = cv2.GaussianBlur(div_abs, (15, 15), 0)

        # Upscale to output resolution
        depth_small = cv2.resize(div_abs, (W, H), interpolation=cv2.INTER_LINEAR)

        d_min, d_max = depth_small.min(), depth_small.max()
        if d_max > d_min:
            # Invert: low divergence = farther away (deeper)
            depth_map = 1.0 - (depth_small - d_min) / (d_max - d_min)
        else:
            depth_map = np.full((H, W), 0.5, dtype=np.float32)

        return depth_map.astype(np.float32)

    # ------------------------------------------------------------------
    def _extract_metrics(self, depth_map):
        """Extract road-surface and obstacle depth statistics."""
        H, W = depth_map.shape

        # Road region (lower-centre of frame)
        ry0 = int(self.road_y_frac[0] * H)
        ry1 = int(self.road_y_frac[1] * H)
        cx0 = int(self.center_x_frac[0] * W)
        cx1 = int(self.center_x_frac[1] * W)

        road_patch = depth_map[ry0:ry1, cx0:cx1]
        forward_patch = depth_map[:ry0, cx0:cx1]  # Upper centre = forward view

        road_depth_mean  = float(np.mean(road_patch))
        road_depth_std   = float(np.std(road_patch))

        # Forward clearance: 5th percentile depth in forward zone
        # Low value means objects are very close (dangerous)
        if forward_patch.size > 0:
            forward_clearance = float(np.percentile(forward_patch, 5))
        else:
            forward_clearance = 1.0

        return {
            "road_depth_mean":   round(road_depth_mean,   4),
            "road_depth_std":    round(road_depth_std,    4),
            "forward_clearance": round(forward_clearance, 4),
        }

    # ------------------------------------------------------------------
    def render_depth_overlay(self, frame, depth_map, alpha=0.4):
        """
        Returns a BGR frame with the depth map overlaid as a colour heatmap.
        Blue = close (low depth), Red = far (high depth).
        """
        depth_uint8 = np.clip(depth_map * 255, 0, 255).astype(np.uint8)
        coloured = cv2.applyColorMap(depth_uint8, cv2.COLORMAP_TURBO)
        coloured_resized = cv2.resize(coloured, (frame.shape[1], frame.shape[0]))
        return cv2.addWeighted(frame, 1 - alpha, coloured_resized, alpha, 0)
