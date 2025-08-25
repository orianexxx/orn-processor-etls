"""Configuration for the Image Embeddings Processor."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


class ImageEmbeddingConfig:
    """Configuration for the Image Embeddings processor with all model settings."""

    def __init__(self, env_file: Optional[Path] = None) -> None:
        """Initialize configuration from environment variables.

        Args:
            env_file: Optional path to .env file to load
        """
        # Load .env file if provided
        if env_file and env_file.exists():
            if load_dotenv:
                load_dotenv(env_file)
            else:
                raise ImportError("python-dotenv is required to load .env files")

        # Model settings
        self.model_name = os.getenv("ORN_EMBEDDING_MODEL_NAME", "jinaai/jina-clip-v2")
        self.model_device = os.getenv("ORN_EMBEDDING_MODEL_DEVICE", "cpu")
        self.model_batch_size = int(os.getenv("ORN_EMBEDDING_BATCH_SIZE", "32"))
        self.embedding_dimension = int(os.getenv("ORN_EMBEDDING_DIMENSION", "512"))

        # Processing settings
        self.max_image_size = int(os.getenv("ORN_EMBEDDING_MAX_IMAGE_SIZE", "2048"))
        self.normalize_embeddings = (
            os.getenv("ORN_EMBEDDING_NORMALIZE", "true").lower() == "true"
        )
        self.use_fp16 = os.getenv("ORN_EMBEDDING_USE_FP16", "auto").lower()

        # Performance settings
        self.max_workers = int(os.getenv("ORN_EMBEDDING_MAX_WORKERS", "4"))
        self.memory_limit_gb = float(os.getenv("ORN_EMBEDDING_MEMORY_LIMIT_GB", "8.0"))

        # Model cache settings
        self.model_cache_dir = Path(
            os.getenv("ORN_EMBEDDING_MODEL_CACHE_DIR", "~/.cache/huggingface")
        ).expanduser()
        self.trust_remote_code = (
            os.getenv("ORN_EMBEDDING_TRUST_REMOTE_CODE", "true").lower() == "true"
        )

        # Timeout settings (seconds)
        self.model_load_timeout = int(
            os.getenv("ORN_EMBEDDING_MODEL_LOAD_TIMEOUT", "300")
        )
        self.inference_timeout = int(os.getenv("ORN_EMBEDDING_INFERENCE_TIMEOUT", "60"))

        # Validation settings
        self.validate_images = (
            os.getenv("ORN_EMBEDDING_VALIDATE_IMAGES", "true").lower() == "true"
        )
        self.skip_corrupted = (
            os.getenv("ORN_EMBEDDING_SKIP_CORRUPTED", "true").lower() == "true"
        )

        # Validate configuration
        self._validate()

    def _validate(self) -> None:
        """Validate configuration values."""
        errors = []

        # Validate model settings
        if not self.model_name:
            errors.append("model_name cannot be empty")

        valid_devices = {"cpu", "cuda", "mps", "auto"}
        if self.model_device not in valid_devices:
            errors.append(f"model_device must be one of {valid_devices}")

        if self.model_batch_size <= 0:
            errors.append("model_batch_size must be positive")

        if self.embedding_dimension <= 0:
            errors.append("embedding_dimension must be positive")

        # Validate processing settings
        if self.max_image_size <= 0:
            errors.append("max_image_size must be positive")

        if self.max_workers <= 0:
            errors.append("max_workers must be positive")

        if self.memory_limit_gb <= 0:
            errors.append("memory_limit_gb must be positive")

        # Validate timeout settings
        if self.model_load_timeout <= 0:
            errors.append("model_load_timeout must be positive")

        if self.inference_timeout <= 0:
            errors.append("inference_timeout must be positive")

        # Create model cache directory if it doesn't exist
        if not self.model_cache_dir.exists():
            try:
                self.model_cache_dir.mkdir(parents=True, exist_ok=True)
            except (OSError, PermissionError) as e:
                errors.append(
                    f"Cannot create model_cache_dir {self.model_cache_dir}: {e}"
                )

        if errors:
            raise ValueError(f"Configuration validation failed: {'; '.join(errors)}")

    @classmethod
    def from_env_file(cls, env_file: Path) -> ImageEmbeddingConfig:
        """Create configuration from an .env file.

        Args:
            env_file: Path to .env file

        Returns:
            ImageEmbeddingConfig instance
        """
        return cls(env_file=env_file)

    def get_model_kwargs(self) -> dict:
        """Get keyword arguments for model loading."""
        kwargs = {
            "trust_remote_code": self.trust_remote_code,
        }

        # Set appropriate dtype based on device and settings
        if self.use_fp16 == "auto":
            if self.model_device == "cuda":
                kwargs["torch_dtype"] = "float16"
            else:
                kwargs["torch_dtype"] = "float32"
        elif self.use_fp16 == "true":
            kwargs["torch_dtype"] = "float16"
        else:
            kwargs["torch_dtype"] = "float32"

        return kwargs

    def __repr__(self) -> str:
        """String representation of config."""
        return (
            f"ImageEmbeddingConfig("
            f"model='{self.model_name}', "
            f"device='{self.model_device}', "
            f"batch_size={self.model_batch_size}, "
            f"dimension={self.embedding_dimension}"
            f")"
        )

