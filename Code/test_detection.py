from ultralytics import YOLO
import cv2

# Load a lightweight instance segmentation model
model = YOLO("yolo11n-seg.pt")

# Analyse the extracted frame
results = model.predict(
    source="test_frame.jpg",
    conf=0.35,
    imgsz=640,
    verbose=False
)

# Save annotated image with boxes and segmentation masks
for result in results:
    output = result.plot()
    cv2.imwrite("test_detection_output.jpg", output)

    print("\nDetected objects:")

    if result.boxes is not None:
        for box in result.boxes:
            class_id = int(box.cls[0])
            label = model.names[class_id]
            confidence = float(box.conf[0])

            print(f"{label}: {confidence:.2f}")

print("\nSaved: test_detection_output.jpg")
