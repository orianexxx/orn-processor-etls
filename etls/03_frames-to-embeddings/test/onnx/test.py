from optimum.onnxruntime import ORTModelForFeatureExtraction
from transformers import AutoModel, AutoProcessor
from PIL import Image

model_id = "jinaai/jina-clip-v2"

device = "cuda"

model = AutoModel.from_pretrained(
    model_id,
    trust_remote_code=True,
    # provider=f"{device.upper()}ExecutionProvider"
)
processor = AutoProcessor.from_pretrained(
    model_id,
    trust_remote_code=True
)

image = Image.open("img.png").convert("RGB")

inputs = processor(images=[image], return_tensors="pt")

outputs = model.get_image_features(**inputs)

print(outputs)
