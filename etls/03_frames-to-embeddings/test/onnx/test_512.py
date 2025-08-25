import numpy as np
from PIL import Image
from transformers import AutoProcessor
from optimum.onnxruntime import ORTModelForFeatureExtraction
import onnxruntime as ort
import torch  # For normalization/slicing

model_id = "jinaai/jina-clip-v2"

# Provider selection (as before, for performance)
available_providers = ort.get_available_providers()
provider_priorities = [
    "TensorrtExecutionProvider",
    "CUDAExecutionProvider",
    "MPSExecutionProvider",
    "CPUExecutionProvider",
]
selected_provider = next(
    (p for p in provider_priorities if p in available_providers), None
)
if selected_provider is None:
    raise ValueError("No valid execution provider available.")

print("Selected provider: ", selected_provider)

model = ORTModelForFeatureExtraction.from_pretrained(
    model_id,
    trust_remote_code=True,
    subfolder="onnx",
    file_name="model.onnx",
    provider=selected_provider,
)
processor = AutoProcessor.from_pretrained(model_id, trust_remote_code=True)

image = Image.open("img.jpg").convert("RGB")
inputs = processor(images=[image], return_tensors="pt")  # Omit text for image-only

# Run inference (gets 1024-dim raw embedding)
outputs = model(**inputs)
embedding = outputs.last_hidden_state  # [1, 1024]

# Truncate to 512 dims (Matryoshka allows this without retraining)
truncate_dim = 512
truncated_embedding = embedding[:, :truncate_dim]  # [1, 512]

# Optional: Normalize for cosine similarity (if your ETL uses normalized vectors)
normalized_truncated = truncated_embedding / truncated_embedding.norm(
    dim=-1, keepdim=True
)

print("Truncated embedding shape:", truncated_embedding.shape)
print("Truncated embedding preview:", truncated_embedding[0][:10].tolist(), "...")
# Use truncated_embedding or normalized_truncated in your ETL/Qdrant
