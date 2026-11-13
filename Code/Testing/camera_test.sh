#!/bin/bash

echo "================================"
echo " Raspberry Pi Camera Test"
echo "================================"
echo

echo "Checking connected cameras..."
rpicam-hello --list-cameras

echo
echo "Capturing test image..."

mkdir -p Code/Testing/camera_test_output

rpicam-still \
    -t 2000 \
    --width 1920 \
    --height 1080 \
    -o Code/Testing/camera_test_output/camera_test.jpg

if [ $? -eq 0 ]; then
    echo
    echo "Camera image capture: SUCCESS"
    echo "Saved to:"
    echo "Code/Testing/camera_test_output/camera_test.jpg"
else
    echo
    echo "Camera image capture: FAILED"
    exit 1
fi

echo
echo "Capturing 5-second test video..."

rpicam-vid \
    -t 5s \
    --width 1920 \
    --height 1080 \
    --framerate 30 \
    -o Code/Testing/camera_test_output/camera_test.h264

if [ $? -eq 0 ]; then
    echo
    echo "Camera video capture: SUCCESS"
    echo "Saved to:"
    echo "Code/Testing/camera_test_output/camera_test.h264"
else
    echo
    echo "Camera video capture: FAILED"
    exit 1
fi

echo
echo "================================"
echo " Camera test completed!"
echo "================================"

#Angle of view -> CHECK