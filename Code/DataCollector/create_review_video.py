#!/usr/bin/env python3
"""Create a 720p Matroska review video using rpicam's recorded frame PTS.

``camera.h264`` is a raw elementary stream, so it has no container timestamps.
The accompanying ``camera.pts`` file is therefore the timing authority.  This
tool decodes every source frame, creates an FFmpeg concat manifest whose frame
durations come from those PTS values, and encodes a variable-frame-rate MKV.

The source H.264 and PTS files are read only.  A frame-count mismatch is an
error: guessing which timestamps belong to which frames would compromise label
alignment.

Usage:
    python3 Code/DataCollector/create_review_video.py runs/run_20261018T163617
    python3 Code/DataCollector/create_review_video.py runs/run_20261018T163617 \
        --output /path/to/review.mkv

Requires FFmpeg (including the libx264 encoder) on the machine doing review.
"""

import argparse
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List


def parse_pts_ms(path: Path) -> List[float]:
    """Read the rpicam timecode-v2 file, retaining only timestamp rows."""
    timestamps = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            timestamp = float(line)
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp in {path} at line {line_number}: {line!r}") from exc
        if timestamp < 0 or (timestamps and timestamp <= timestamps[-1]):
            raise ValueError(f"Timestamps in {path} must be strictly increasing and non-negative.")
        timestamps.append(timestamp)
    if not timestamps:
        raise ValueError(f"No valid timestamps found in {path}")
    return timestamps


def ffconcat_quote(path: Path) -> str:
    """Quote a POSIX path for an ffconcat ``file`` line."""
    return str(path.resolve()).replace("'", r"'\\''")


def write_concat_manifest(frame_paths: List[Path], timestamps_ms: List[float], manifest: Path) -> None:
    """Write a VFR concat manifest with original PTS-derived frame durations."""
    if len(frame_paths) != len(timestamps_ms):
        raise ValueError(
            f"Frame count mismatch: decoded {len(frame_paths)} video frames but found "
            f"{len(timestamps_ms)} timestamps. Refusing to create a misaligned review video."
        )

    # PTS stores each frame's display time. The final frame has no following PTS,
    # so use the median cadence; this affects only the video's end duration, not
    # the presentation time of any labelled frame.
    intervals_s = [(later - earlier) / 1000.0 for earlier, later in zip(timestamps_ms, timestamps_ms[1:])]
    final_duration_s = statistics.median(intervals_s) if intervals_s else 1 / 30

    with manifest.open("w", encoding="utf-8", newline="\n") as file:
        file.write("ffconcat version 1.0\n")
        for index, frame_path in enumerate(frame_paths):
            file.write(f"file '{ffconcat_quote(frame_path)}'\n")
            # image2 otherwise advertises each PNG as 25 FPS and rounds the
            # concat timestamps to 40 ms. A microsecond input timebase retains
            # the precision available in rpicam's millisecond PTS values.
            file.write("option framerate 1000000\n")
            duration_s = intervals_s[index] if index < len(intervals_s) else final_duration_s
            # Six decimals retains camera.pts' microsecond precision (it is in ms).
            file.write(f"duration {duration_s:.6f}\n")

        # The final frame's duration controls only the end of the file; it does
        # not change any frame presentation timestamp. Do not add a duplicate
        # image here: it would create an extra displayed frame in some FFmpeg
        # versions.


def run(command: List[str]) -> None:
    print("+", " ".join(command))
    subprocess.run(command, check=True)


def create_review_video(run_dir: Path, output: Path, overwrite: bool) -> Path:
    source = run_dir / "camera.h264"
    pts_file = run_dir / "camera.pts"
    if not source.is_file():
        raise FileNotFoundError(f"Source video not found: {source}")
    if not pts_file.is_file():
        raise FileNotFoundError(f"Camera timestamp file not found: {pts_file}")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg was not found on PATH. Install FFmpeg, then run this command again.")

    timestamps_ms = parse_pts_ms(pts_file)
    output = output.resolve()
    if output == source.resolve():
        raise ValueError("The review output must not replace camera.h264.")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {output}. Pass --overwrite to replace only that output file.")
    output.parent.mkdir(parents=True, exist_ok=True)

    # Keep temporary lossless PNG frames beside the run where space availability
    # is most predictable. TemporaryDirectory removes them on both success/failure.
    with tempfile.TemporaryDirectory(prefix=".review_video_", dir=run_dir) as temporary_dir:
        temp = Path(temporary_dir)
        frame_pattern = temp / "frame_%09d.png"
        decode_command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "h264", "-i", str(source),
            "-map", "0:v:0", "-an", "-sn",
            "-vf", "scale=-2:720:flags=lanczos",
            "-fps_mode", "passthrough",
            "-start_number", "0", str(frame_pattern),
        ]
        run(decode_command)
        frames = sorted(temp.glob("frame_*.png"))
        if not frames:
            raise RuntimeError("FFmpeg decoded no video frames.")

        concat_manifest = temp / "frames.ffconcat"
        write_concat_manifest(frames, timestamps_ms, concat_manifest)
        encode_command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-y" if overwrite else "-n",
            "-f", "concat", "-safe", "0", "-i", str(concat_manifest),
            "-map", "0:v:0", "-an",
            "-fps_mode", "vfr",
            "-enc_time_base", "1:1000000",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p",
            str(output),
        ]
        run(encode_command)

    print(f"Created timing-preserved 720p review video: {output}")
    print(f"Frames: {len(timestamps_ms)} | timing source: {pts_file}")
    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a 720p VFR MKV from camera.h264 using camera.pts timing.")
    parser.add_argument("run_dir", type=Path, help="Run directory containing camera.h264 and camera.pts")
    parser.add_argument(
        "--output", type=Path, default=None,
        help="Output MKV path (default: <run_dir>/review_720p.mkv)",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing review MKV, never source files")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    run_dir = args.run_dir.resolve()
    output = args.output if args.output else run_dir / "review_720p.mkv"
    try:
        create_review_video(run_dir, output, args.overwrite)
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
