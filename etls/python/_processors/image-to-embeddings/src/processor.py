"""image_embeddings_processor.py – Reusable image embeddings processor using CLIP models.

Agnostic to any specific ETL. The consumer passes a config object with the
required attributes (see `ImageEmbeddingConfigProtocol`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Protocol, Tuple, Union

import torch
from PIL import Image


logger = logging.getLogger(__name__)


@dataclass
class EmbeddingResult:
    """Result of image embedding operation."""

    image_path: Path
    embedding: Optional[List[float]]  # None if processing failed
    success: bool
    error: Optional[str] = None


class ImageEmbeddingConfigProtocol(Protocol):
    """Minimal protocol the processor expects from a config object."""

    @property
    def model_name(self) -> str: ...

    @property
    def model_device(self) -> str: ...

    @property
    def model_batch_size(self) -> int: ...

    @property
    def embedding_dimension(self) -> int: ...


class ImageEmbeddingError(RuntimeError):
    """Base class for image embedding errors."""

    pass


class ModelLoadError(ImageEmbeddingError):
    """Raised when model loading fails."""

    pass


class ImageProcessingError(ImageEmbeddingError):
    """Raised when image processing fails."""

    pass


class EmbeddingComputationError(ImageEmbeddingError):
    """Raised when embedding computation fails."""

    pass


class ImageEmbeddingProcessor:
    """Process images to generate embeddings using CLIP models."""

    def __init__(self, config: ImageEmbeddingConfigProtocol) -> None:
        self.config = config
        self.device = self._select_device(config.model_device)
        self.model = None
        self.processor = None
        self._needs_truncation = False
        self._load_model()

    def _select_device(self, pref: str) -> torch.device:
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
        """Load the embedding model based on configuration."""
        try:
            name = self.config.model_name.lower()
            if "jina-clip" in name:
                from transformers import AutoModel, AutoProcessor

                self.model = AutoModel.from_pretrained(
                    self.config.model_name,
                    trust_remote_code=True,
                    torch_dtype=(
                        torch.float16 if self.device.type == "cuda" else torch.float32
                    ),
                ).to(self.device)
                self.processor = AutoProcessor.from_pretrained(
                    self.config.model_name, trust_remote_code=True
                )
            else:
                # Default to standard CLIP models
                from transformers import CLIPModel, CLIPProcessor

                model_name = self.config.model_name or "openai/clip-vit-base-patch32"
                self.model = CLIPModel.from_pretrained(model_name).to(self.device)
                self.processor = CLIPProcessor.from_pretrained(model_name)

            self.model.eval()
            self._validate_dimension()
            logger.info(
                f"Loaded model '{self.config.model_name}' on device '{self.device}'"
            )

        except Exception as e:
            raise ModelLoadError(
                f"Failed to load model '{self.config.model_name}': {e}"
            ) from e

    def _validate_dimension(self) -> None:
        """Validate that the model produces embeddings of expected dimension."""
        try:
            dim = self.get_embedding_dimension()
            if dim != self.config.embedding_dimension:
                if dim == 1024 and self.config.embedding_dimension == 512:
                    self._needs_truncation = True
                    logger.info(
                        f"Model outputs {dim}D embeddings, will truncate to {self.config.embedding_dimension}D"
                    )
                else:
                    raise ModelLoadError(
                        f"Model embedding dimension mismatch: model={dim}, expected={self.config.embedding_dimension}"
                    )
        except Exception as e:
            raise ModelLoadError(f"Failed to validate embedding dimension: {e}") from e

    def get_embedding_dimension(self) -> int:
        """Get the actual embedding dimension from the model."""
        dummy = Image.new("RGB", (224, 224), color="white")
        with torch.no_grad():
            vec = self._encode_batch([dummy])[0]
            return len(vec)

    def _encode_batch(self, images: List[Image.Image]) -> List[List[float]]:
        """Encode a batch of PIL images to embeddings."""
        try:
            with torch.no_grad():
                inputs = self.processor(images=images, return_tensors="pt").to(
                    self.device
                )
                image_features = self.model.get_image_features(**inputs)

                if self._needs_truncation:
                    image_features = image_features[
                        ..., : self.config.embedding_dimension
                    ]

                # Normalize embeddings
                image_features = image_features / image_features.norm(
                    dim=-1, keepdim=True
                )

                return image_features.cpu().float().numpy().tolist()

        except Exception as e:
            raise EmbeddingComputationError(
                f"Failed to encode batch of {len(images)} images: {e}"
            ) from e

    def encode_image(self, image_path: Path) -> EmbeddingResult:
        """Encode a single image to an embedding."""
        try:
            # Load and validate image
            image = Image.open(image_path).convert("RGB")

            # Generate embedding
            embedding = self._encode_batch([image])[0]

            return EmbeddingResult(
                image_path=image_path, embedding=embedding, success=True
            )

        except Exception as e:
            logger.warning(f"Failed to process image {image_path}: {e}")
            return EmbeddingResult(
                image_path=image_path, embedding=None, success=False, error=str(e)
            )

    def encode_images(self, image_paths: List[Path]) -> List[EmbeddingResult]:
        """Encode multiple images to embeddings with batching."""
        if not image_paths:
            return []

        results = []

        # Process images in batches
        for i in range(0, len(image_paths), self.config.model_batch_size):
            batch_paths = image_paths[i : i + self.config.model_batch_size]
            batch_images: List[Image.Image] = []
            valid_indices: List[int] = []

            # Load batch images
            for j, path in enumerate(batch_paths):
                try:
                    image = Image.open(path).convert("RGB")
                    batch_images.append(image)
                    valid_indices.append(j)
                except Exception as e:
                    logger.warning(f"Failed to load image {path}: {e}")
                    results.append(
                        EmbeddingResult(
                            image_path=path, embedding=None, success=False, error=str(e)
                        )
                    )

            # Process valid images
            if batch_images:
                try:
                    embeddings = self._encode_batch(batch_images)

                    # Match embeddings back to original paths
                    for k, embedding in enumerate(embeddings):
                        if k < len(valid_indices):
                            original_idx = valid_indices[k]
                            path = batch_paths[original_idx]
                            results.append(
                                EmbeddingResult(
                                    image_path=path, embedding=embedding, success=True
                                )
                            )

                except Exception as e:
                    # Mark all batch images as failed
                    for j in valid_indices:
                        path = batch_paths[j]
                        results.append(
                            EmbeddingResult(
                                image_path=path,
                                embedding=None,
                                success=False,
                                error=str(e),
                            )
                        )

        return results

    def is_available(self) -> bool:
        """Check if the processor is ready to process images."""
        return self.model is not None and self.processor is not None

    def get_device_info(self) -> dict:
        """Get information about the device being used."""
        device_info = {
            "device": str(self.device),
            "type": self.device.type,
        }

        if self.device.type == "cuda":
            device_info["gpu_name"] = (
                torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
            )
            device_info["gpu_memory"] = (
                torch.cuda.get_device_properties(0).total_memory
                if torch.cuda.is_available()
                else None
            )

        return device_info


def find_image_files(directory: Path, recursive: bool = True) -> List[Path]:
    """Find image files in a directory."""
    image_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}

    if not directory.is_dir():
        raise ValueError(f"Path {directory} is not a directory")

    image_files = []

    if recursive:
        for ext in image_extensions:
            image_files.extend(directory.rglob(f"*{ext}"))
            image_files.extend(directory.rglob(f"*{ext.upper()}"))
    else:
        for ext in image_extensions:
            image_files.extend(directory.glob(f"*{ext}"))
            image_files.extend(directory.glob(f"*{ext.upper()}"))

    return sorted(image_files)

