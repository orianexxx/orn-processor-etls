"""Local Embedding Processor for Frames→Embeddings ETL (no external context deps)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import torch
from PIL import Image
import onnxruntime as ort
from optimum.onnxruntime import ORTModelForFeatureExtraction
from transformers import AutoProcessor


@dataclass
class EmbeddingConfig:
    model_name: str
    model_device: str = "cpu"  # cpu, cuda, mps
    model_batch_size: int = 32
    embedding_dim: int = 512


class EmbeddingProcessor:
    def __init__(self, cfg: EmbeddingConfig, hf_hub_offline: bool = False):
        self.cfg = cfg
        self.device = self._select_device(cfg.model_device)
        self.model = None
        self.processor = None
        self.providers = None
        self.hf_hub_offline = hf_hub_offline
        self._needs_truncation = False
        self._load_model()

    def _select_device(self, pref: str):
        """Select device with automatic GPU detection."""
        if pref == "auto":
            # Auto-detect best available device
            if torch.cuda.is_available():
                return torch.device("cuda")
            elif torch.backends.mps.is_available():
                return torch.device("mps")
            else:
                return torch.device("cpu")
        elif pref == "cuda" and torch.cuda.is_available():
            return torch.device("cuda")
        elif pref == "mps" and torch.backends.mps.is_available():
            return torch.device("mps")
        else:
            return torch.device("cpu")

    def _load_model(self) -> None:
        name = self.cfg.model_name.lower()
        self.providers = [
            "TensorrtExecutionProvider",
            "CUDAExecutionProvider",
            # "MPSExecutionProvider",
            "CPUExecutionProvider",
        ]
        if "jina-clip" in name:
            from transformers import AutoProcessor
            from optimum.onnxruntime import ORTModelForFeatureExtraction

            # self.model = AutoModel.from_pretrained(
            #    self.cfg.model_name,
            #    trust_remote_code=True,
            #    local_files_only=self.hf_hub_offline,
            #    torch_dtype=torch.float16 if self.device.type == "cuda" else torch.float32,
            # ).to(self.device)

            self.model = ORTModelForFeatureExtraction.from_pretrained(
                self.cfg.model_name,
                trust_remote_code=True,
                local_files_only=self.hf_hub_offline,
                subfolder="onnx",
                file_name="model.onnx",  # Use "model_fp16.onnx" if available in repo for native FP16
                provider=providers[0],  # Start with TensorRT
                provider_options=provider_options,
                session_options=session_options,
            )
            self.processor = AutoProcessor.from_pretrained(
                self.cfg.model_name,
                trust_remote_code=True,
                local_files_only=self.hf_hub_offline,
            )
        else:
            # Prefer stable CLIP defaults that don't require timm/torchvision
            from transformers import CLIPModel, CLIPProcessor

            model_name = self.cfg.model_name or "openai/clip-vit-base-patch32"
            self.model = CLIPModel.from_pretrained(
                model_name,
                trust_remote_code=True,
                local_files_only=self.hf_hub_offline,
            ).to(self.device)
            self.processor = CLIPProcessor.from_pretrained(
                model_name,
                trust_remote_code=True,
                local_files_only=self.hf_hub_offline,
            )
        # self.model.eval()
        # self._validate_dimension()

    def _validate_dimension(self) -> None:
        dim = self.get_embedding_dimension()
        if dim != self.cfg.embedding_dim:
            if dim == 1024 and self.cfg.embedding_dim == 512:
                self._needs_truncation = True
            else:
                raise RuntimeError(
                    f"Embedding dim mismatch: model={dim}, expected={self.cfg.embedding_dim}"
                )

    def get_embedding_dimension(self) -> int:
        dummy = Image.new("RGB", (224, 224), color="white")
        vec = self._encode_batch([dummy])[0]
        return len(vec)

    def _encode_batch(self, images: List[Image.Image]) -> List[List[float]]:
        inputs = self.processor(
            images=images, text=[""] * len(images), return_tensors="pt"
        )  # Dummy text required for ONNX
        outputs = self.model(**inputs)
        image_features = outputs.last_hidden_state
        if self._needs_truncation:
            image_features = image_features[:, : self.cfg.embedding_dim]
        image_features = image_features / image_features.norm(dim=-1, keepdim=True)
        return image_features.cpu().float().numpy().tolist()

    def encode_frames(self, frame_paths: List[Path]) -> List[Optional[List[float]]]:
        if not frame_paths:
            return []
        images: List[Image.Image] = []
        valid_idx: List[int] = []
        for i, p in enumerate(frame_paths):
            try:
                images.append(Image.open(p).convert("RGB"))
                valid_idx.append(i)
            except Exception:
                continue
        if not images:
            return [None] * len(frame_paths)
        batch_size = min(self.cfg.model_batch_size, len(images))
        all_vecs: List[List[float]] = []
        for i in range(0, len(images), batch_size):
            all_vecs.extend(self._encode_batch(images[i : i + batch_size]))
        # Scatter into original order (skip failed)
        out: List[Optional[List[float]]] = [None] * len(frame_paths)
        for i, vec in enumerate(all_vecs):
            if i < len(valid_idx):
                out[valid_idx[i]] = vec
        # Preserve alignment with frame_paths by returning None for failed entries
        return out
