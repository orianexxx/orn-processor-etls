"""Image Embeddings Processor - Clean package exports."""

from .config import ImageEmbeddingConfig
from .processor import (
    ImageEmbeddingProcessor,
    EmbeddingResult,
    ImageEmbeddingError,
    ModelLoadError,
    ImageProcessingError,
    EmbeddingComputationError,
    find_image_files,
)

__all__ = [
    # Core classes
    "ImageEmbeddingProcessor",
    "ImageEmbeddingConfig",
    "EmbeddingResult",
    # Exceptions
    "ImageEmbeddingError",
    "ModelLoadError",
    "ImageProcessingError",
    "EmbeddingComputationError",
    # Utilities
    "find_image_files",
]

__version__ = "0.1.0"

