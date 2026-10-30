import numpy as np


def compute_iou(boxA, boxB):
    """
    Computes Intersection-over-Union (IoU) of two boxes [x1, y1, x2, y2].
    """
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[2], boxB[2])
    yB = min(boxA[3], boxB[3])

    inter_w = max(0.0, xB - xA)
    inter_h = max(0.0, yB - yA)
    inter_area = inter_w * inter_h

    boxA_area = (boxA[2] - boxA[0]) * (boxA[3] - boxA[1])
    boxB_area = (boxB[2] - boxB[0]) * (boxB[3] - boxB[1])

    union_area = boxA_area + boxB_area - inter_area
    if union_area <= 0:
        return 0.0

    return inter_area / union_area


class ObjectTracker:
    """
    Robust IoU-based multi-object tracker for dashcam video feeds.
    Assigns persistent tracking IDs across consecutive frames without external dependencies.
    """
    def __init__(self, iou_threshold=0.25, max_age_frames=4):
        self.iou_threshold = iou_threshold
        self.max_age_frames = max_age_frames
        self.next_id = 1
        # tracks: {track_id: {"box": box, "label": label, "age": age, "hits": hits}}
        self.tracks = {}

    def update(self, detections):
        """
        Updates tracks with detections from current frame.
        detections: list of dicts with keys "box", "label", "confidence", "timestamp"
        Returns list of detections augmented with "track_id".
        """
        tracked_results = []
        unmatched_dets = list(range(len(detections)))
        track_ids = list(self.tracks.keys())

        # Match existing tracks with detections via IoU greedy matching
        matched_tracks = set()
        matched_dets = set()

        if track_ids and detections:
            # Pairwise IoU matrix
            iou_matrix = np.zeros((len(track_ids), len(detections)))
            for t_idx, trk_id in enumerate(track_ids):
                for d_idx, det in enumerate(detections):
                    if self.tracks[trk_id]["label"] == det["label"]:
                        iou_matrix[t_idx, d_idx] = compute_iou(self.tracks[trk_id]["box"], det["box"])

            while True:
                max_val = np.max(iou_matrix) if iou_matrix.size > 0 else 0.0
                if max_val < self.iou_threshold:
                    break
                t_idx, d_idx = np.unravel_index(np.argmax(iou_matrix), iou_matrix.shape)
                trk_id = track_ids[t_idx]
                
                # Assign track_id
                self.tracks[trk_id]["box"] = detections[d_idx]["box"]
                self.tracks[trk_id]["age"] = 0
                self.tracks[trk_id]["hits"] += 1
                
                det_copy = dict(detections[d_idx])
                det_copy["track_id"] = trk_id
                tracked_results.append(det_copy)

                matched_tracks.add(trk_id)
                matched_dets.add(d_idx)

                # Invalidate row and column
                iou_matrix[t_idx, :] = -1.0
                iou_matrix[:, d_idx] = -1.0

        # Unmatched detections become new tracks
        for d_idx, det in enumerate(detections):
            if d_idx not in matched_dets:
                trk_id = self.next_id
                self.next_id += 1
                self.tracks[trk_id] = {
                    "box": det["box"],
                    "label": det["label"],
                    "age": 0,
                    "hits": 1
                }
                det_copy = dict(det)
                det_copy["track_id"] = trk_id
                tracked_results.append(det_copy)

        # Increment age of unmatched tracks and purge dead tracks
        dead_ids = []
        for trk_id, trk in self.tracks.items():
            if trk_id not in matched_tracks:
                trk["age"] += 1
                if trk["age"] > self.max_age_frames:
                    dead_ids.append(trk_id)

        for d_id in dead_ids:
            del self.tracks[d_id]

        return tracked_results

