from pathlib import Path
from ultralytics import YOLO


class ObjectDetector:
    """
    Detects road objects (vehicles, pedestrians, cyclists) using YOLO.
    """
    TARGET_CLASSES = {
        0: "person",
        1: "bicycle",
        2: "car",
        3: "motorcycle",
        5: "bus",
        7: "truck",
        9: "traffic light",
        11: "stop sign"
    }

    def __init__(self, model_path="models/yolo11n-seg.pt", conf_thresh=0.35, imgsz=640):
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            # Try searching in parent or current dir
            alt_path = Path(__file__).resolve().parent.parent / "models" / "yolo11n-seg.pt"
            if alt_path.exists():
                self.model_path = alt_path
            else:
                self.model_path = Path("yolo11n-seg.pt")

        self.model = YOLO(str(self.model_path))
        self.conf_thresh = conf_thresh
        self.imgsz = imgsz

    def detect_frame(self, frame_bgr, timestamp=0.0):
        """
        Runs object detection on a single frame.
        Returns list of detected bounding boxes and class metadata.
        """
        results = self.model.predict(
            source=frame_bgr,
            conf=self.conf_thresh,
            imgsz=self.imgsz,
            verbose=False
        )

        detections = []
        for result in results:
            if result.boxes is None:
                continue

            for box in result.boxes:
                cls_id = int(box.cls[0])
                if cls_id not in self.TARGET_CLASSES:
                    continue

                conf = float(box.conf[0])
                x1, y1, x2, y2 = map(float, box.xyxy[0].tolist())

                detections.append({
                    "timestamp": round(timestamp, 2),
                    "class_id": cls_id,
                    "label": self.TARGET_CLASSES[cls_id],
                    "confidence": round(conf, 2),
                    "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)]
                })

        return detections

