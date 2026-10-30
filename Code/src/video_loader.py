import json
import subprocess
from pathlib import Path
import cv2


class VideoLoader:
    def __init__(self, video_path, override_fps=None):
        self.video_path = Path(video_path)
        if not self.video_path.exists():
            raise FileNotFoundError(f"Video file not found: {self.video_path}")
        self.metadata = self._probe_metadata()
        if override_fps and override_fps > 0:
            self.metadata["fps"] = float(override_fps)

    def _probe_metadata(self):
        command = [
            "ffprobe",
            "-v", "error",
        ]
        if self.video_path.suffix.lower() == ".h264":
            command.extend(["-f", "h264"])

        command.extend([
            "-select_streams", "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,codec_name",
            "-of", "json",
            str(self.video_path)
        ])

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True
            )
            info = json.loads(result.stdout)
            stream = info["streams"][0]

            num, den = map(int, stream["r_frame_rate"].split("/"))
            fps = float(num) / float(den) if den != 0 else 30.0

            return {
                "width": int(stream["width"]),
                "height": int(stream["height"]),
                "fps": fps,
                "codec": stream.get("codec_name", "unknown")
            }
        except Exception:
            # Fallback probe via OpenCV if ffprobe fails
            cap = cv2.VideoCapture(str(self.video_path))
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            cap.release()
            return {
                "width": w or 1920,
                "height": h or 1080,
                "fps": fps if fps > 0 else 30.0,
                "codec": "unknown"
            }

    @property
    def fps(self):
        return self.metadata["fps"]

    @property
    def resolution(self):
        return self.metadata["width"], self.metadata["height"]

    def open(self):
        return cv2.VideoCapture(str(self.video_path))
