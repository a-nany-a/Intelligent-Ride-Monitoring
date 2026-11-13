from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models"
OUTPUTS_DIR = BASE_DIR / "outputs"
YOLO_MODEL_PATH = MODELS_DIR / "yolo11n-seg.pt"

# Sampling Rates (FPS)
DEFAULT_MOTION_FPS = 10.0   # 10 fps captures fast turns and speed bump pitch transients
DEFAULT_OBJECT_FPS = 2.0   # 2 fps for object detection to remain fast and responsive

# Event Thresholds
# Motion / Stop detection
STOP_MOTION_THRESHOLD = 0.40       # Average optical flow magnitude below which vehicle is stationary
MIN_STOP_DURATION_SEC = 1.5        # Minimum seconds stationary to declare STOP

# Turn & U-Turn detection
# Horizontal flow rate (pixels/sec or per frame at normalized resolution)
TURN_FLOW_RATE_THRESHOLD = 4.0     # Mean horizontal shift in background region
MIN_TURN_DURATION_SEC = 1.0        # Minimum duration for LEFT or RIGHT turn
UTURN_ACCUMULATED_HEADING = 120.0  # Degrees or integrated turn magnitude threshold for U-turn
UTURN_MAX_DURATION_SEC = 12.0      # Max time window for U-turn maneuver

# Speed bump detection
PITCH_SPIKE_THRESHOLD = 6.0        # Vertical flow transient magnitude in road/horizon region
SPEED_BUMP_WINDOW_SEC = 1.5

# Allowed Event Labels
EVENT_LABELS = [
    "LEFT",
    "RIGHT",
    "U_TURN",
    "SPEED_BUMP",
    "STOP",
    "STRAIGHT",
    "UNCERTAIN"
]

