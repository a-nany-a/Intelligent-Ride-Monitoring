import ollama

response = ollama.chat(
    model="gemma3:4b",
    messages=[
        {
            "role": "user",
            "content": (
                "Analyze this road scene from a vehicle-mounted camera. "
                "Describe the road, visible vehicles, pedestrians, "
                "road conditions, obstacles and potential hazards. "
                "Return structured JSON. Do not infer movement or "
                "rider behaviour from a single image."
            ),
            "images": ["test_frame.jpg"],
        }
    ],
)

print(response["message"]["content"])
