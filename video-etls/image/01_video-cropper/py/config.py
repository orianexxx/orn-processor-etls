"""config.py – service configuration

Provides configuration for the video cropper service, loading from
environment variables and .env files.
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Default .env file location
DEFAULT_ENV_PATH = Path("/home/quantium/labs/oriane/orn-processor-etls/video-etls/image/01_video-cropper/.env")

# Required environment variables
REQUIRED_VARS = [
    "INPUT_PATH",
    "OUTPUT_PATH",
]


@dataclass
class AppConfig:
    """Strongly-typed configuration for the video cropper service."""

    # Required paths
    input_path: Path
    output_path: Path
    
    # Temporary directories
    tmp_dir: Path
    crop_tmp_dir: Path

    # AWS credentials and S3 settings
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: str = "us-east-1"
    s3_bucket: Optional[str] = None
    s3_endpoint_url: Optional[str] = None

    # Crop detection settings
    crop_probes: int = 5
    crop_clip_secs: int = 5
    crop_safe_margin: int = 4
    crop_hwaccel: Optional[str] = None
    crop_detect_args: str = "24:16:0"

    # FFmpeg encoding settings
    crop_encoder: str = "libx264"
    crop_preset: str = "medium"
    crop_tune: str = "film"
    crop_cq: int = 23

    # RabbitMQ settings
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = 5672
    rabbitmq_username: str = "guest"
    rabbitmq_password: str = "guest"
    rabbitmq_queue: str = "video-processing"

    # Logging settings
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "AppConfig":
        """Load configuration from environment variables.
        
        Args:
            env_file: Optional .env file path to load. If not provided,
                     will try default location then current directory.
        """
        # Load .env file
        if env_file and env_file.exists():
            load_dotenv(env_file)
        elif DEFAULT_ENV_PATH.exists():
            load_dotenv(DEFAULT_ENV_PATH)
        else:
            # Try current directory as fallback
            load_dotenv()

        # Validate required variables
        missing_vars = []
        for var in REQUIRED_VARS:
            if not os.getenv(var):
                missing_vars.append(var)
        
        if missing_vars:
            print(f"Error: Missing required environment variables: {', '.join(missing_vars)}")
            print(f"Please set these variables in your .env file or environment.")
            sys.exit(1)

        # Get TMP_DIR with default
        tmp_dir = os.getenv("TMP_DIR", "/tmp")
        
        return cls(
            input_path=Path(os.getenv("INPUT_PATH")),
            output_path=Path(os.getenv("OUTPUT_PATH")),
            tmp_dir=Path(tmp_dir),
            crop_tmp_dir=Path(os.getenv("CROP_TMP_DIR", tmp_dir)),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            aws_region=os.getenv("AWS_REGION", "us-east-1"),
            s3_bucket=os.getenv("S3_BUCKET"),
            s3_endpoint_url=os.getenv("S3_ENDPOINT_URL"),
            crop_probes=int(os.getenv("ORN_CROP_PROBES", "5")),
            crop_clip_secs=int(os.getenv("ORN_CROP_CLIP_SECS", "5")),
            crop_safe_margin=int(os.getenv("ORN_CROP_SAFE_MARGIN", "4")),
            crop_hwaccel=os.getenv("ORN_CROP_HWACCEL") or None,
            crop_detect_args=os.getenv("ORN_CROP_DETECT_ARGS", "24:16:0"),
            crop_encoder=os.getenv("ORN_CROP_ENCODER", "libx264"),
            crop_preset=os.getenv("ORN_CROP_PRESET", "medium"),
            crop_tune=os.getenv("ORN_CROP_TUNE", "film"),
            crop_cq=int(os.getenv("ORN_CROP_CQ", "23")),
            rabbitmq_host=os.getenv("RABBITMQ_HOST", "localhost"),
            rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
            rabbitmq_username=os.getenv("RABBITMQ_USERNAME", "guest"),
            rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
            rabbitmq_queue=os.getenv("RABBITMQ_QUEUE", "video-processing"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )

    def validate(self) -> None:
        """Validate configuration settings.
        
        Raises:
            ValueError: If configuration is invalid
        """
        errors = []
        
        # Validate paths
        if not self.input_path:
            errors.append("input_path cannot be empty")
        if not self.output_path:
            errors.append("output_path cannot be empty")
        
        # Validate numeric ranges
        if self.crop_clip_secs <= 0:
            errors.append("crop_clip_secs must be positive")
        if self.crop_cq < 0 or self.crop_cq > 51:
            errors.append("crop_cq must be between 0 and 51")
        if self.crop_safe_margin < 0:
            errors.append("crop_safe_margin must be non-negative")
        if self.crop_probes <= 0:
            errors.append("crop_probes must be positive")
        if self.rabbitmq_port <= 0 or self.rabbitmq_port > 65535:
            errors.append("rabbitmq_port must be between 1 and 65535")
        
        # Validate string values
        valid_log_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if self.log_level.upper() not in valid_log_levels:
            errors.append(f"log_level must be one of {valid_log_levels}")
        
        if errors:
            raise ValueError(f"Configuration validation failed:\n  - " + "\n  - ".join(errors))
