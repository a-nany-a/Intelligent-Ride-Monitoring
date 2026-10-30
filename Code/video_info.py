import json
import subprocess
from pathlib import Path

VIDEO = "camera.h264"


def get_video_info(video):
    video_path = Path(video)
    
    # Try probing directly first, fallback to '-f h264' if raw stream
    command = [
        "ffprobe",
        "-v", "error",
    ]
    if video_path.suffix.lower() == ".h264":
        command.extend(["-f", "h264"])
    command.extend([
        "-select_streams", "v:0",
        "-show_entries",
        "stream=width,height,r_frame_rate",
        "-of", "json",
        str(video_path)
    ])

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True
    )

    info = json.loads(result.stdout)
    stream = info["streams"][0]

    numerator, denominator = map(
        int, stream["r_frame_rate"].split("/")
    )

    fps = numerator / denominator

    return {
        "width": stream["width"],
        "height": stream["height"],
        "fps": fps
    }


if __name__ == "__main__":
    info = get_video_info(VIDEO)

    print("Video information:")
    print(f"Resolution: {info['width']}x{info['height']}")
    print(f"FPS: {info['fps']}")

