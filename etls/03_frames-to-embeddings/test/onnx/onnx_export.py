import torch
from transformers import CLIPVisionModel

model_id = "jinaai/jina-clip-v2"
dtype = torch.float16
output_file = "orn_vision_model_fp16.onnx"
device = "cuda" if torch.cuda.is_available() else "cpu"

# Load vision model only
model = CLIPVisionModel.from_pretrained(model_id, trust_remote_code=True, torch_dtype=dtype)
model.eval()
model.to(device)

# Dummy input for ONNX export
# batch size: 1, RGB color channels: 3, model image height: 512, model image width: 512
dummy_input = torch.randn(1, 3, 512, 512, dtype=dtype, device=device)

# Export to ONNX
torch.onnx.export(
    model,
    dummy_input,
    output_file,
    input_names=["pixel_values"],
    output_names=["image_features"],
    opset_version=17,
    dynamic_axes={
        "pixel_values": {0: "batch_size", 2: "height", 3: "width"},
        "image_features": {0: "batch_size"}
    },
    do_constant_folding=True,
)

print(f"✅ ONNX model {output_file} exported")
