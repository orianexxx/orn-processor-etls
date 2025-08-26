"""Optimal Embedding Processor for Jina CLIP V2 with ONNX/TensorRT for production."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import torch
import onnxruntime as ort
from optimum.onnxruntime import ORTModelForFeatureExtraction
from transformers import AutoProcessor, AutoImageProcessor
from PIL import Image
import numpy as np
import logging


@dataclass
class EmbeddingConfig:
    """Configuration for the EmbeddingProcessor."""

    model_name: str = "jinaai/jina-clip-v2"
    model_batch_size: int = (
        128  # Tune based on GPU memory (e.g., 128 for A100 with FP16)
    )
    embedding_dim: int = 512  # Truncate to this dim (Matryoshka-compatible)


class EmbeddingProcessor:
    """EmbeddingProcessor for Jina CLIP V2 with ONNX/TensorRT for production."""

    def __init__(self, cfg: EmbeddingConfig, hf_hub_offline: bool = False):
        self.cfg = cfg
        self.hf_hub_offline = hf_hub_offline
        self.model = None
        self.processor = None
        self._needs_truncation = cfg.embedding_dim != 1024
        self._load_model()
        # For parallel image loading (I/O-bound)
        self.executor = ThreadPoolExecutor(max_workers=12)  # Tune workers to CPU cores

    def _load_model(self) -> None:
        """Load the model."""
        # Optimal session options
        session_options = ort.SessionOptions()
        session_options.enable_mem_pattern = True
        session_options.graph_optimization_level = (
            ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        )

        # Select provider: TensorRT for peak perf, fallback to CUDA
        available_providers = ort.get_available_providers()
        selected_provider = (
            "TensorrtExecutionProvider"
            if "TensorrtExecutionProvider" in available_providers
            else (
                "CUDAExecutionProvider"
                if "CUDAExecutionProvider" in available_providers
                else "CPUExecutionProvider"
            )
        )

        # Provider-specific optimizations (FP16 for speed/memory)
        provider_options = {}
        if selected_provider == "TensorrtExecutionProvider":
            max_batch = self.cfg.model_batch_size
            provider_options = {
                "trt_fp16_enable": True,
                "trt_engine_cache_enable": True,
                "trt_engine_cache_path": "./trt_cache",  # Cache dir for reusable engines
                "trt_profile_min_shapes": "pixel_values:1x3x224x224,input_ids:1x2,attention_mask:1x2",
                "trt_profile_opt_shapes": f"pixel_values:{max_batch}x3x224x224,input_ids:{max_batch}x2,attention_mask:{max_batch}x2",
                "trt_profile_max_shapes": f"pixel_values:{max_batch}x3x224x224,input_ids:{max_batch}x2,attention_mask:{max_batch}x2",
            }
        elif selected_provider == "CUDAExecutionProvider":
            provider_options = {"enable_cuda_graph": True}

        logging.info(
            f"Loading model from {self.cfg.model_name} with provider {selected_provider}"
        )
        # Load model (use pre-quantized if available offline; e.g., after running Optimum quantizer)
        self.session = ort.InferenceSession(
            '/models/orn_vision_model_fp16.onnx',
            providers=['CUDAExecutionProvider'],
            sess_options=session_options
        )
        self.image_processor = AutoImageProcessor.from_pretrained(
            "jinaai/jina-clip-v2",
            trust_remote_code=True,
            local_files_only=self.hf_hub_offline
        )
        #self.model = ORTModelForFeatureExtraction.from_pretrained(
        #    self.cfg.model_name,
        #    trust_remote_code=True,
        #    subfolder="onnx",
        #    file_name="model_fp16.onnx",  # Replace with "model_quantized.onnx" if quantized offline for INT8
        #    provider=selected_provider,
        #    provider_options=provider_options,
        #    session_options=session_options,
        #    local_files_only=self.hf_hub_offline,
        #)
        #self.processor = AutoProcessor.from_pretrained(
        #    self.cfg.model_name,
        #    trust_remote_code=True,
        #    local_files_only=self.hf_hub_offline,
        #)

    def _load_image(self, path: Path) -> Optional[Image.Image]:
        """Load an image from a path."""
        try:
            return Image.open(path).convert("RGB")
        except Exception as e:
            logging.error(f"Error loading image {path}: {e}")
            return None

    def _encode_batch(self, images: List[Image.Image]) -> List[List[float]]:
        """Encode a batch of images into embeddings."""
        inputs = self.image_processor(images, return_tensors="np")['pixel_values']
        inputs = inputs.half()
        #inputs = self.processor(
        #    images=images, text=[""] * len(images), return_tensors="pt"
        #)
        outputs = self.session.run(None, {'pixel_values': np.array(inputs)})
        #outputs = self.model(**inputs)
        image_features = outputs[0]
        #image_features = outputs.last_hidden_state
        #if self._needs_truncation:
        #    image_features = image_features[:, : self.cfg.embedding_dim]
        logging.info(f"Image features shape: {image_features.shape}")
        image_features = image_features / np.linalg.norm(image_features, axis=-1, keepdims=True)
        #image_features = image_features / image_features.norm(dim=-1, keepdim=True)
        logging.info(f"Normalized image features shape: {image_features.shape}")
        return image_features.tolist()
        #return image_features.float().numpy().tolist()

    def encode_frames(self, frame_paths: List[Path]) -> List[Optional[List[float]]]:
        """Encode frames into embeddings."""
        if not frame_paths:
            return []

        # Parallel image loading for speed in large-scale ETL
        futures = [self.executor.submit(self._load_image, p) for p in frame_paths]
        images = []
        valid_idx = []
        for i, future in enumerate(as_completed(futures)):
            img = future.result()
            if img is not None:
                images.append(img)
                valid_idx.append(i)  # Original index

        logging.info(f"Loaded {len(images)} images")

        if not images:
            return [None] * len(frame_paths)

        batch_size = self.cfg.model_batch_size
        all_vecs: List[List[float]] = []
        for i in range(0, len(images), batch_size):
            all_vecs.extend(self._encode_batch(images[i : i + batch_size]))

        logging.info(f"Encoded {len(all_vecs)} embeddings")

        # Map back to original order
        out: List[Optional[List[float]]] = [None] * len(frame_paths)
        for i, vec in enumerate(all_vecs):
            out[valid_idx[i]] = vec
        logging.info(f"Mapped back to original order: {out}")
        return out
