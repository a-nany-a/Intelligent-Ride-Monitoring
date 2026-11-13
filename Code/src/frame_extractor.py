import cv2
from pathlib import Path


class FrameExtractor:
    """
    Extracts or streams video frames at a specified target frame rate.
    Avoids loading all frames into memory or cluttering disk when streaming.
    """
    def __init__(self, video_loader, target_fps=10.0, pts_s=None):
        """pts_s: optional array of TRUE frame times in seconds (from camera.pts).
        Without it, time = frame_idx / fps, which drifts by 6-12 s on long rides
        because the Pi drops frames."""
        self.loader = video_loader
        self.pts_s = pts_s
        self.target_fps = target_fps
        self.video_fps = self.loader.fps
        # Calculate step in video frames
        self.frame_step = max(1, round(self.video_fps / self.target_fps))
        self.actual_sampled_fps = self.video_fps / self.frame_step

    def stream_frames(self, max_seconds=None):
        """
        Yields (timestamp_sec, frame_idx, frame) tuples.
        """
        cap = self.loader.open()
        frame_idx = 0
        sampled_count = 0

        try:
            while cap.isOpened():
                ret, frame = cap.read()
                if not ret:
                    break

                if frame_idx % self.frame_step == 0:
                    if self.pts_s is not None and frame_idx < len(self.pts_s):
                        timestamp = float(self.pts_s[frame_idx])
                    else:
                        timestamp = frame_idx / self.video_fps
                    if max_seconds is not None and timestamp > max_seconds:
                        break
                    yield timestamp, frame_idx, frame
                    sampled_count += 1

                frame_idx += 1
        finally:
            cap.release()

    def extract_to_disk(self, output_dir, max_frames=None):
        """
        Extracts sampled frames to a directory on disk.
        """
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        count = 0
        for timestamp, idx, frame in self.stream_frames():
            if max_frames and count >= max_frames:
                break
            fname = out_path / f"frame_{count:06d}.jpg"
            cv2.imwrite(str(fname), frame)
            count += 1
        return count

