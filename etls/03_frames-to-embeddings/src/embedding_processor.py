"""Optimal Embedding Processor for Jina CLIP V2 with ONNX/TensorRT for production."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import onnxruntime as ort
from transformers import AutoProcessor, AutoImageProcessor
from PIL import Image
import numpy as np
import os
import logging


@dataclass
class EmbeddingConfig:
    """Configuration for the EmbeddingProcessor."""

    vision_model_name: str
    orn_onnx_vision_model_name: str
    orn_onnx_models_path: str
    orn_trt_models_path: str
    batch_size: int = 32
    embedding_dim: int = 512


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

        color_channels = 3
        image_size = 512
        providers = [
            ("TensorrtExecutionProvider", {
                "trt_fp16_enable": True,
                "trt_engine_cache_enable": True,
                "trt_engine_cache_path": self.cfg.orn_trt_models_path,
                "trt_profile_min_shapes": f"pixel_values:1x{color_channels}x{image_size}x{image_size}",
                "trt_profile_opt_shapes": f"pixel_values:{self.cfg.batch_size}x{color_channels}x{image_size}x{image_size}",
                "trt_profile_max_shapes": f"pixel_values:{self.cfg.batch_size}x{color_channels}x{image_size}x{image_size}"
            }),
            "CUDAExecutionProvider",
            "CPUExecutionProvider"
        ]

        available_providers = ort.get_available_providers()
        selected_providers = [p for p in providers if p in available_providers]

        logging.info(f"Loading model from {self.cfg.orn_onnx_vision_model_name} with providers precedence {selected_providers}")

        self.session = ort.InferenceSession(
            os.path.join(self.cfg.orn_onnx_models_path, self.cfg.orn_onnx_vision_model_name),
            providers=selected_providers,
            sess_options=session_options
        )
        self.image_processor = AutoImageProcessor.from_pretrained(
            self.cfg.vision_model_name,
            trust_remote_code=True,
            local_files_only=self.hf_hub_offline
        )

    def _load_image(self, path: Path) -> Optional[Image.Image]:
        """Load an image from a path."""
        try:
            return Image.open(path).convert("RGB")
        except Exception as e:
            logging.error(f"Error loading image {path}: {e}")
            return None

    def _encode_batch(self, images: List[Image.Image]) -> List[List[float]]:
        """Encode a batch of images into embeddings."""
        inputs = self.image_processor(images, return_tensors="np")["pixel_values"]
        inputs = inputs.half()
        outputs = self.session.run(None, {"pixel_values": np.array(inputs)})
        image_features = outputs[1]
        if self._needs_truncation:
            image_features = image_features[:, : self.cfg.embedding_dim]
        logging.info(f"Image features shape: {image_features.shape}")
        image_features = image_features / np.linalg.norm(image_features, axis=-1, keepdims=True)
        logging.info(f"Normalized image features shape: {image_features.shape}")
        return image_features.tolist()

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
