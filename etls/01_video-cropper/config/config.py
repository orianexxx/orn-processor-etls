"""config.py – service configuration

Provides configuration for the video cropper service, loading from
environment variables and .env files.

Usage:
    # Import and use the new AppConfig
    from config import AppConfig, get_config

    # Get configuration (loads from .env automatically)
    config = get_config()
    print(config.input_path)
    print(config.output_path)

    # Or load from a specific .env file
    from config import load_config
    config = load_config(Path('/path/to/.env'))

    # For backward compatibility, ServiceConfig is still available
    from config import ServiceConfig
    config = ServiceConfig.from_env()

Environment Variables:
    Required:
        INPUT_PATH: Path to input video file
        OUTPUT_PATH: Path to output video file

    Optional (with defaults):
        TMP_DIR: Temporary directory (default: /tmp)
        CROP_TMP_DIR: Crop temporary directory (default: mirrors TMP_DIR)
        See .env.sample for full list of available variables

The module will automatically load from:
    1. config/.env
    2. Current directory .env (if above doesn't exist)
    3. Environment variables
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Default .env file location
DEFAULT_ENV_PATH = Path("config/.env")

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
    s3_input_bucket: Optional[str] = None
    s3_output_bucket: Optional[str] = None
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
    rabbitmq_vhost: str = "/"
    rabbitmq_protocol: str = "amqp"
    rabbitmq_port: int = 5672
    rabbitmq_username: str = "guest"
    rabbitmq_password: str = "guest"
    rabbitmq_queue_name: str = "video-cropper.q"
    rabbitmq_dlq_exchange_name: str = "video-cropper.dlx"
    rabbitmq_dlq_exchange_routing_key: str = "video-cropper"
    rabbitmq_next_queue_exchange_name: str = "video-to-frames.qx"
    rabbitmq_next_queue_exchange_routing_key: str = "video-to-frames"

    # Pod lifecycle control
    job_message_limit: int = 100

    # Retry settings
    max_retries: int = 3
    retry_backoff_base: int = 60  # Base retry backoff in seconds

    # Health check settings
    health_check_port: int = 8080

    # Monitoring settings
    metrics_enabled: bool = True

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

        # Resolve endpoint URL supporting multiple env aliases
        _s3_endpoint = (
            os.getenv("S3_ENDPOINT_URL")
            or os.getenv("AWS_ENDPOINT_URL_S3")
            or os.getenv("AWS_S3_ENDPOINT_URL")
            or os.getenv("AWS_S3_ENDPOINT")
        )

        return cls(
            input_path=Path(os.getenv("INPUT_PATH")),
            output_path=Path(os.getenv("OUTPUT_PATH")),
            tmp_dir=Path(tmp_dir),
            crop_tmp_dir=Path(os.getenv("CROP_TMP_DIR", tmp_dir)),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            aws_region=os.getenv("AWS_REGION", "us-east-1"),
            s3_bucket=os.getenv("S3_BUCKET"),
            s3_input_bucket=os.getenv("S3_INPUT_BUCKET", os.getenv("S3_BUCKET")),
            s3_output_bucket=os.getenv("S3_OUTPUT_BUCKET", os.getenv("S3_BUCKET")),
            s3_endpoint_url=_s3_endpoint,
            crop_probes=int(os.getenv("ORN_CROP_PROBES", "5")),
            crop_clip_secs=int(os.getenv("ORN_CROP_CLIP_SECS", "5")),
            crop_safe_margin=int(os.getenv("ORN_CROP_SAFE_MARGIN", "4")),
            crop_hwaccel=os.getenv("ORN_CROP_HWACCEL") or None,
            crop_detect_args=os.getenv("ORN_CROP_DETECT_ARGS", "24:16:0"),
            crop_encoder=os.getenv("ORN_CROP_ENCODER", "libx264"),
            crop_preset=os.getenv("ORN_CROP_PRESET", "ultrafast"),
            crop_tune=os.getenv("ORN_CROP_TUNE", "film"),
            crop_cq=int(os.getenv("ORN_CROP_CQ", "23")),
            rabbitmq_host=os.getenv("RABBITMQ_HOST", "localhost"),
            rabbitmq_vhost=os.getenv("RABBITMQ_VHOST", "/"),
            rabbitmq_protocol=os.getenv("RABBITMQ_PROTOCOL", "amqp"),
            rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
            rabbitmq_username=os.getenv("RABBITMQ_USERNAME", "guest"),
            rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
            rabbitmq_queue_name=os.getenv("RABBITMQ_QUEUE_NAME", "video-cropper.q"),
            rabbitmq_dlq_exchange_name=os.getenv("RABBITMQ_DLQ_EXCHANGE_NAME", "video-cropper.dlq"),
            rabbitmq_dlq_exchange_routing_key=os.getenv("RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY", "video-cropper"),
            rabbitmq_next_queue_exchange_name=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME", "video-to-frames.qx"),
            rabbitmq_next_queue_exchange_routing_key=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY", "video-to-frames"),
            job_message_limit=int(os.getenv("JOB_MESSAGE_LIMIT", "100")),
            # Default to 0 (no app-level retries) to avoid hot-loop
            max_retries=int(os.getenv("MAX_RETRIES", "0")),
            retry_backoff_base=int(os.getenv("RETRY_BACKOFF_BASE", "60")),
            health_check_port=int(os.getenv("HEALTH_CHECK_PORT", "8080")),
            metrics_enabled=os.getenv("METRICS_ENABLED", "true").lower() == "true",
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
        if self.job_message_limit <= 0:
            errors.append("job_message_limit must be positive")
        if self.max_retries < 0:
            errors.append("max_retries must be non-negative")
        if self.retry_backoff_base <= 0:
            errors.append("retry_backoff_base must be positive")
        if self.health_check_port <= 0 or self.health_check_port > 65535:
            errors.append("health_check_port must be between 1 and 65535")

        # Validate string values
        valid_log_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if self.log_level.upper() not in valid_log_levels:
            errors.append(f"log_level must be one of {valid_log_levels}")

        if errors:
            raise ValueError(f"Configuration validation failed:\n  - " + "\n  - ".join(errors))


# ServiceConfig class for backward compatibility
class ServiceConfig:
    """Configuration for the video cropper service (backward compatibility).

    This class maintains backward compatibility with existing code that uses
    the old ServiceConfig interface.
    """

    def __init__(
        self,
        tmp_dir: Optional[Path] = None,
        crop_clip_secs: int = 10,
        crop_detect_args: str = "32:2:0",
        crop_safe_margin: int = 0,
        crop_hwaccel: Optional[str] = None,
        crop_encoder: str = "libx264",
        crop_preset: str = "medium",
        crop_tune: str = "film",
        crop_cq: int = 18,
        s3_bucket: Optional[str] = None,
        s3_input_bucket: Optional[str] = None,
        s3_output_bucket: Optional[str] = None,
        s3_region: str = "us-east-1",
        s3_endpoint_url: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        rabbitmq_host: str = "localhost",
        rabbitmq_port: int = 5672,
        rabbitmq_vhost: str = "/",
        rabbitmq_protocol: str = "amqp",
        rabbitmq_username: str = "guest",
        rabbitmq_password: str = "guest",
        rabbitmq_queue_name: str = "video-cropper.q",
        rabbitmq_dlq_exchange_name: str = "video-cropper.dlx",
        rabbitmq_dlq_exchange_routing_key: str = "video-cropper",
        rabbitmq_next_queue_exchange_name: str = "video-to-frames.qx",
        rabbitmq_next_queue_exchange_routing_key: str = "video-to-frames",
        job_message_limit: int = 100,
        max_retries: int = 3,
        retry_backoff_base: int = 60,
        health_check_port: int = 8080,
        metrics_enabled: bool = True,
        log_level: str = "INFO",
    ):
        """Initialize service configuration.

        Args:
            tmp_dir: Temporary directory for processing
            crop_clip_secs: Seconds to analyze for crop detection
            crop_detect_args: FFmpeg cropdetect filter arguments
            crop_safe_margin: Safe margin pixels to add to crop
            crop_hwaccel: Hardware acceleration type (cuda, qsv, etc.)
            crop_encoder: Video encoder to use
            crop_preset: Encoding preset
            crop_tune: Encoding tune parameter
            crop_cq: Constant quality value
            s3_bucket: S3 bucket name for storage
            s3_region: AWS region
            rabbitmq_host: RabbitMQ server host
            rabbitmq_port: RabbitMQ server port
            rabbitmq_username: RabbitMQ username
            rabbitmq_password: RabbitMQ password
            rabbitmq_queue: RabbitMQ queue name
            log_level: Logging level
        """
        self.tmp_dir = tmp_dir or Path("/tmp/video-cropper")
        self.crop_clip_secs = crop_clip_secs
        self.crop_detect_args = crop_detect_args
        self.crop_safe_margin = crop_safe_margin
        self.crop_hwaccel = crop_hwaccel
        self.crop_encoder = crop_encoder
        self.crop_preset = crop_preset
        self.crop_tune = crop_tune
        self.crop_cq = crop_cq
        self.s3_bucket = s3_bucket
        self.s3_input_bucket = s3_input_bucket
        self.s3_output_bucket = s3_output_bucket
        self.s3_region = s3_region
        self.s3_endpoint_url = s3_endpoint_url
        self.aws_access_key_id = aws_access_key_id
        self.aws_secret_access_key = aws_secret_access_key
        self.rabbitmq_host = rabbitmq_host
        self.rabbitmq_port = rabbitmq_port
        self.rabbitmq_vhost = rabbitmq_vhost
        self.rabbitmq_protocol = rabbitmq_protocol
        self.rabbitmq_username = rabbitmq_username
        self.rabbitmq_password = rabbitmq_password
        self.rabbitmq_queue_name = rabbitmq_queue_name
        self.rabbitmq_dlq_exchange_name = rabbitmq_dlq_exchange_name
        self.rabbitmq_dlq_exchange_routing_key = rabbitmq_dlq_exchange_routing_key
        self.rabbitmq_next_queue_exchange_name = rabbitmq_next_queue_exchange_name
        self.rabbitmq_next_queue_exchange_routing_key = rabbitmq_next_queue_exchange_routing_key
        self.job_message_limit = job_message_limit
        self.max_retries = max_retries
        self.retry_backoff_base = retry_backoff_base
        self.health_check_port = health_check_port
        self.metrics_enabled = metrics_enabled
        self.log_level = log_level

        # Default to 0 (no app-level retries) to avoid hot-loop; configurable via env
        self.rabbitmq_max_retries = max_retries
        self.rabbitmq_retry_ttl_base = retry_backoff_base * 1000  # Convert to milliseconds
        self.rabbitmq_retry_ttl_multiplier = 2
        self.rabbitmq_retry_ttl_max = 3600000  # 1 hour in milliseconds

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "ServiceConfig":
        """Load configuration from environment variables.

        Args:
            env_file: Optional .env file path to load

        Returns:
            ServiceConfig instance
        """
        # Load .env file
        if env_file and env_file.exists():
            load_dotenv(env_file)
        elif DEFAULT_ENV_PATH.exists():
            load_dotenv(DEFAULT_ENV_PATH)
        else:
            # Try current directory as fallback
            load_dotenv()

        # Check if new-style required variables exist
        if os.getenv("INPUT_PATH") and os.getenv("OUTPUT_PATH"):
            # Convert AppConfig to ServiceConfig for backward compatibility
            app_config = AppConfig.from_env(env_file)
            return cls(
                tmp_dir=app_config.crop_tmp_dir,
                crop_clip_secs=app_config.crop_clip_secs,
                crop_detect_args=app_config.crop_detect_args,
                crop_safe_margin=app_config.crop_safe_margin,
                crop_hwaccel=app_config.crop_hwaccel,
                crop_encoder=app_config.crop_encoder,
                crop_preset=app_config.crop_preset,
                crop_tune=app_config.crop_tune,
                crop_cq=app_config.crop_cq,
                s3_bucket=app_config.s3_bucket,
                s3_input_bucket=app_config.s3_input_bucket,
                s3_output_bucket=app_config.s3_output_bucket,
                s3_region=app_config.aws_region,
                rabbitmq_host=app_config.rabbitmq_host,
                rabbitmq_port=app_config.rabbitmq_port,
                rabbitmq_username=app_config.rabbitmq_username,
                rabbitmq_password=app_config.rabbitmq_password,
                rabbitmq_queue_name = app_config.rabbitmq_queue_name,
                rabbitmq_dlq_exchange_name = app_config.rabbitmq_dlq_exchange_name,
                rabbitmq_dlq_exchange_routing_key = app_config.rabbitmq_dlq_exchange_routing_key,
                rabbitmq_next_queue_exchange_name = app_config.rabbitmq_next_queue_exchange_name,
                rabbitmq_next_queue_exchange_routing_key = app_config.rabbitmq_next_queue_exchange_routing_key,
                job_message_limit=app_config.job_message_limit,
                max_retries=app_config.max_retries,
                retry_backoff_base=app_config.retry_backoff_base,
                health_check_port=app_config.health_check_port,
                metrics_enabled=app_config.metrics_enabled,
                log_level=app_config.log_level,
                s3_endpoint_url=app_config.s3_endpoint_url,
                aws_access_key_id=app_config.aws_access_key_id,
                aws_secret_access_key=app_config.aws_secret_access_key,
            )

        # Fallback to old environment variables for backward compatibility
        # Get TMP_DIR with default
        tmp_dir = os.getenv("TMP_DIR", "/tmp")

        # Resolve endpoint URL supporting multiple env aliases
        _s3_endpoint = (
            os.getenv("S3_ENDPOINT_URL")
            or os.getenv("AWS_ENDPOINT_URL_S3")
            or os.getenv("AWS_S3_ENDPOINT_URL")
            or os.getenv("AWS_S3_ENDPOINT")
        )

        return cls(
            tmp_dir=Path(os.getenv("CROP_TMP_DIR", tmp_dir)),
            crop_clip_secs=int(os.getenv("CROP_CLIP_SECS", os.getenv("ORN_CROP_CLIP_SECS", "10"))),
            crop_detect_args=os.getenv("CROP_DETECT_ARGS", os.getenv("ORN_CROP_DETECT_ARGS", "32:2:0")),
            crop_safe_margin=int(os.getenv("CROP_SAFE_MARGIN", os.getenv("ORN_CROP_SAFE_MARGIN", "0"))),
            crop_hwaccel=os.getenv("CROP_HWACCEL", os.getenv("ORN_CROP_HWACCEL")) or None,
            crop_encoder=os.getenv("CROP_ENCODER", os.getenv("ORN_CROP_ENCODER", "libx264")),
            crop_preset=os.getenv("CROP_PRESET", os.getenv("ORN_CROP_PRESET", "ultrafast")),
            crop_tune=os.getenv("CROP_TUNE", os.getenv("ORN_CROP_TUNE", "film")),
            crop_cq=int(os.getenv("CROP_CQ", os.getenv("ORN_CROP_CQ", "18"))),
            s3_bucket=os.getenv("S3_BUCKET"),
            s3_input_bucket=os.getenv("S3_INPUT_BUCKET", os.getenv("S3_BUCKET", "oriane-contents")),
            s3_output_bucket=os.getenv("S3_OUTPUT_BUCKET", os.getenv("S3_BUCKET", "oriane-crops")),
            s3_region=os.getenv("S3_REGION", os.getenv("AWS_REGION", "us-east-1")),
            s3_endpoint_url=_s3_endpoint,
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            rabbitmq_host=os.getenv("RABBITMQ_HOST", "localhost"),
            rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
            rabbitmq_vhost=os.getenv("RABBITMQ_VHOST", "/"),
            rabbitmq_protocol=os.getenv("RABBITMQ_PROTOCOL", "amqp"),
            rabbitmq_username=os.getenv("RABBITMQ_USERNAME", "guest"),
            rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
            rabbitmq_queue_name=os.getenv("RABBITMQ_QUEUE_NAME", "video-cropper.q"),
            rabbitmq_dlq_exchange_name=os.getenv("RABBITMQ_DLQ_EXCHANGE_NAME", "video-cropper.dlq"),
            rabbitmq_dlq_exchange_routing_key=os.getenv("RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY", "video-cropper.dlq"),
            rabbitmq_next_queue_exchange_name=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME", "video-cropper.qx"),
            rabbitmq_next_queue_exchange_routing_key=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY", "video-cropper.qx"),
            job_message_limit=int(os.getenv("JOB_MESSAGE_LIMIT", "100")),
            # Default to 0 (no app-level retries) to avoid hot-loop
            max_retries=int(os.getenv("MAX_RETRIES", "0")),
            retry_backoff_base=int(os.getenv("RETRY_BACKOFF_BASE", "60")),
            health_check_port=int(os.getenv("HEALTH_CHECK_PORT", "8080")),
            metrics_enabled=os.getenv("METRICS_ENABLED", "true").lower() == "true",
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )

    def validate(self) -> None:
        """Validate configuration settings.

        Raises:
            ValueError: If configuration is invalid
        """
        if self.crop_clip_secs <= 0:
            raise ValueError("crop_clip_secs must be positive")
        if self.crop_cq < 0 or self.crop_cq > 51:
            raise ValueError("crop_cq must be between 0 and 51")
        if self.crop_safe_margin < 0:
            raise ValueError("crop_safe_margin must be non-negative")


# Module-level configuration instance
_app_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """Get the application configuration.

    Returns:
        AppConfig instance with validated configuration

    Raises:
        SystemExit: If required environment variables are missing
        ValueError: If configuration validation fails
    """
    global _app_config
    if _app_config is None:
        _app_config = AppConfig.from_env()
        _app_config.validate()
    return _app_config


def load_config(env_file: Optional[Path] = None) -> AppConfig:
    """Load and validate configuration from environment.

    Args:
        env_file: Optional .env file path to load

    Returns:
        AppConfig instance with validated configuration

    Raises:
        SystemExit: If required environment variables are missing
        ValueError: If configuration validation fails
    """
    global _app_config
    _app_config = AppConfig.from_env(env_file)
    _app_config.validate()
    return _app_config


# Try to load configuration at import time if required variables are present
# This ensures early validation of configuration
try:
    # Only auto-load if .env file exists at default location
    if DEFAULT_ENV_PATH.exists():
        load_dotenv(DEFAULT_ENV_PATH)
        # Check if required variables are present
        if all(os.getenv(var) for var in REQUIRED_VARS):
            _app_config = AppConfig.from_env()
            _app_config.validate()
except Exception as e:
    # Log the error but don't exit - allow the module to be imported
    print(f"Warning: Failed to auto-load configuration: {e}", file=sys.stderr)
    _app_config = None
