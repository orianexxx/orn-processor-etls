"""Configuration for the Video Cropper Processor."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


class VideoCropperConfig:
    """Configuration for the Video Cropper processor with all FFmpeg settings."""

    def __init__(
        self, env_file: Optional[Path] = None, tmp_dir: Optional[Path] = None
    ) -> None:
        """Initialize configuration from environment variables.

        Args:
            env_file: Optional path to .env file to load
            tmp_dir: Temporary directory for processing (required)
        """
        # Load .env file if provided
        if env_file and env_file.exists():
            if load_dotenv:
                load_dotenv(env_file)
            else:
                raise ImportError("python-dotenv is required to load .env files")

        # Required parameter
        if tmp_dir is None:
            raise ValueError("tmp_dir is required")
        self.tmp_dir = Path(tmp_dir)

        # Worker settings
        self.crop_max_cpu_workers = max(
            1, int(os.getenv("ORN_CROP_MAX_CPU_WORKERS", "1"))
        )
        self.crop_max_gpu_workers = max(
            0, int(os.getenv("ORN_CROP_MAX_GPU_WORKERS", "1"))
        )

        # Core detection settings
        self.crop_probes = int(os.getenv("ORN_CROP_PROBES", "3"))
        self.crop_clip_secs = int(os.getenv("ORN_CROP_CLIP_SECS", "2"))
        self.crop_safe_margin = int(os.getenv("ORN_CROP_SAFE_MARGIN", "4"))
        self.crop_detect_args = os.getenv("ORN_CROP_DETECT_ARGS", "24:16:0")
        self.crop_min_ratio = float(os.getenv("ORN_CROP_MIN_RATIO", "0.10"))
        self.crop_downscale = float(os.getenv("ORN_CROP_DOWNSCALE", "0.5"))

        # Hardware acceleration
        self.crop_hwaccel = os.getenv("ORN_CROP_HWACCEL", "cuda") or None

        # Encoder settings
        self.crop_encoder = os.getenv("ORN_CROP_ENCODER", "h264_nvenc")
        self.crop_preset = os.getenv("ORN_CROP_PRESET", "p5")
        self.crop_tune = os.getenv("ORN_CROP_TUNE", "hq")
        self.crop_cq = int(os.getenv("ORN_CROP_CQ", "23"))

        # Advanced FFmpeg settings
        self.crop_ffmpeg_path = os.getenv("ORN_CROP_FFMPEG_PATH", "ffmpeg")
        self.crop_ffmpeg_threads = int(os.getenv("ORN_CROP_FFMPEG_THREADS", "0"))
        self.crop_nvenc_session_limit = int(
            os.getenv("ORN_CROP_NVENC_SESSION_LIMIT", "0")
        )
        self.crop_target_fps = int(os.getenv("ORN_CROP_TARGET_FPS", "0"))
        self.crop_pixel_format = os.getenv("ORN_CROP_PIXEL_FORMAT", "yuv420p")
        self.crop_scaler = os.getenv("ORN_CROP_SCALER", "lanczos")
        self.crop_faststart = os.getenv("ORN_CROP_FASTSTART", "true").lower() == "true"
        self.crop_video_bitrate = int(os.getenv("ORN_CROP_VIDEO_BITRATE", "0"))

        # GOP/temporal settings
        self.crop_gop_size = int(os.getenv("ORN_CROP_GOP_SIZE", "240"))
        self.crop_bframes = int(os.getenv("ORN_CROP_BFRAMES", "3"))
        self.crop_lookahead = int(os.getenv("ORN_CROP_LOOKAHEAD", "0"))

        # Timeout settings
        self.crop_detect_timeout = int(os.getenv("ORN_CROP_DETECT_TIMEOUT", "300"))
        self.crop_encode_timeout = int(os.getenv("ORN_CROP_ENCODE_TIMEOUT", "1800"))

        # Validate configuration
        self._validate()

    def _validate(self) -> None:
        """Validate configuration values."""
        errors = []

        # Validate core settings
        if self.crop_probes <= 0:
            errors.append("crop_probes must be positive")
        if self.crop_clip_secs <= 0:
            errors.append("crop_clip_secs must be positive")
        if self.crop_safe_margin < 0:
            errors.append("crop_safe_margin must be non-negative")
        if not (0.0 <= self.crop_min_ratio <= 1.0):
            errors.append("crop_min_ratio must be between 0.0 and 1.0")
        if not (0.1 <= self.crop_downscale <= 1.0):
            errors.append("crop_downscale must be between 0.1 and 1.0")
        if not (0 <= self.crop_cq <= 51):
            errors.append("crop_cq must be between 0 and 51")

        # Validate timeouts
        if self.crop_detect_timeout <= 0:
            errors.append("crop_detect_timeout must be positive")
        if self.crop_encode_timeout <= 0:
            errors.append("crop_encode_timeout must be positive")

        # Validate tmp directory
        if not self.tmp_dir.exists():
            try:
                self.tmp_dir.mkdir(parents=True, exist_ok=True)
            except (OSError, PermissionError) as e:
                errors.append(f"Cannot create tmp_dir {self.tmp_dir}: {e}")

        if errors:
            raise ValueError(f"Configuration validation failed: {'; '.join(errors)}")

    @classmethod
    def from_env_file(cls, env_file: Path, tmp_dir: Path) -> VideoCropperConfig:
        """Create configuration from an .env file.

        Args:
            env_file: Path to .env file
            tmp_dir: Temporary directory for processing

        Returns:
            VideoCropperConfig instance
        """
        return cls(env_file=env_file, tmp_dir=tmp_dir)

    def __repr__(self) -> str:
        """String representation of config."""
        return (
            f"VideoCropperConfig("
            f"probes={self.crop_probes}, "
            f"clip_secs={self.crop_clip_secs}, "
            f"encoder='{self.crop_encoder}', "
            f"hwaccel='{self.crop_hwaccel}', "
            f"tmp_dir='{self.tmp_dir}'"
            f")"
        )
