import numpy as np
from PIL import Image
from transformers import AutoProcessor
from optimum.onnxruntime import ORTModelForFeatureExtraction
import onnxruntime as ort

model_id = "jinaai/jina-clip-v2"

# sanity: see what providers are available
print("providers:", ort.get_available_providers())


providers = [
    "TensorrtExecutionProvider",
    "CUDAExecutionProvider",
    "MPSExecutionProvider",
    "CPUExecutionProvider",
]

model = ORTModelForFeatureExtraction.from_pretrained(
    model_id,
    trust_remote_code=True,
    subfolder="onnx",
    file_name="model.onnx",
    provider="CPUExecutionProvider",
)

processor = AutoProcessor.from_pretrained(model_id, trust_remote_code=True)

image = Image.open("img.jpg").convert("RGB")

# Process the image (empty text to focus on image embedding)
inputs = processor(images=[image], text=[""], return_tensors="pt")

# Run inference
outputs = model(**inputs)

# Extract the embedding (last_hidden_state)
embedding = outputs.last_hidden_state

# Normalize the embedding (L2 norm for cosine similarity)
normalized_embedding = embedding / embedding.norm(dim=-1, keepdim=True)

print("Embedding shape:", embedding.shape)
print("Embedding:", embedding)
print("Normalized embedding preview:", normalized_embedding[0][:10].tolist(), "...")
