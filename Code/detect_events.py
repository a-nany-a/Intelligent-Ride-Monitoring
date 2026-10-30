import os
import re
import json
import csv
import subprocess
from pathlib import Path
import ollama

VIDEO = "camera.h264"
FRAME_DIR = Path("phase3_frames")
MODEL = "gemma3:4b"

# Sample one frame per second.
SAMPLE_RATE = 1

# Analyse 8 consecutive frames in each request.
BATCH_SIZE = 8

EVENT_LABELS = {
    "LEFT", "RIGHT", "SPEED_BUMP",
    "STOP", "U_TURN", "STRAIGHT", "UNCERTAIN"
}


def extract_frames():
    FRAME_DIR.mkdir(exist_ok=True)

    existing = list(FRAME_DIR.glob("frame_*.jpg"))

    if existing:
        print(f"Using {len(existing)} previously extracted frames.")
        return

    print("Extracting frames from video...")

    command = [
        "ffmpeg", "-y",
        "-i", VIDEO,
        "-vf", f"fps={SAMPLE_RATE}",
        "-q:v", "2",
        str(FRAME_DIR / "frame_%06d.jpg")
    ]

    subprocess.run(command, check=True)


def analyse_batch(batch, batch_number):
    images = [str(path) for _, path in batch]

    timestamps = [
        timestamp for timestamp, _ in batch
    ]

    prompt = f"""
You are analysing consecutive frames from a forward-facing
vehicle camera recording.

The frames are ordered chronologically.

Their timestamps in seconds are:
{timestamps}

Identify visible driving events using ONLY visual evidence.

Allowed labels:
LEFT, RIGHT, SPEED_BUMP, STOP, U_TURN, STRAIGHT, UNCERTAIN.

Rules:

1. LEFT:
   The visible road trajectory or camera viewpoint clearly
   indicates a left turn.

2. RIGHT:
   The visible road trajectory or camera viewpoint clearly
   indicates a right turn.

3. U_TURN:
   A clear reversal of travel direction is visible.

4. SPEED_BUMP:
   A raised speed breaker or road hump is visibly present.
   Do not label ordinary road markings as speed bumps.

5. STOP:
   The video provides clear evidence that the vehicle
   has stopped. A single static-looking frame is insufficient.

6. STRAIGHT:
   The vehicle visibly follows a relatively straight road.

7. Do not infer movement from one frame alone.
   Compare consecutive frames.

8. Do not invent events when evidence is insufficient.
   Use UNCERTAIN when necessary.

9. Do not use GPS, IMU, or external information.

Return ONLY valid JSON in this format:

{{
  "events": [
    {{
      "label": "LEFT",
      "start_time": 10,
      "end_time": 13,
      "confidence": 0.85,
      "visual_evidence": "The road trajectory visibly curves left."
    }}
  ]
}}

If no event can be established, return an empty events list.
"""

    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt,
                "images": images
            }
        ],
        options={"temperature": 0}
    )

    text = response["message"]["content"]

    # Remove Markdown code fences if the model adds them.
    text = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()

    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        print(f"Could not parse batch {batch_number}.")
        print(text)
        return []

    events = []

    for event in result.get("events", []):
        if event.get("label") not in EVENT_LABELS:
            continue

        events.append(event)

    return events


def main():
    if not Path(VIDEO).exists():
        raise FileNotFoundError(f"Cannot find {VIDEO}")

    extract_frames()

    frames = sorted(FRAME_DIR.glob("frame_*.jpg"))

    if not frames:
        raise RuntimeError("No frames extracted.")

    all_events = []

    for start in range(0, len(frames), BATCH_SIZE):
        batch_frames = frames[start:start + BATCH_SIZE]

        batch = [
            (start + i, path)
            for i, path in enumerate(batch_frames)
        ]

        print(
            f"Analysing frames {start + 1} "
            f"to {start + len(batch)} of {len(frames)}"
        )

        events = analyse_batch(
            batch,
            start // BATCH_SIZE + 1
        )

        all_events.extend(events)

    with open("events.json", "w") as f:
        json.dump(all_events, f, indent=4)

    with open("events.csv", "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "label",
                "start_time",
                "end_time",
                "confidence",
                "visual_evidence"
            ]
        )

        writer.writeheader()
        writer.writerows(all_events)

    print("\nEvent detection completed!")
    print("Saved events.json")
    print("Saved events.csv")


if __name__ == "__main__":
    main()