"""config.py – Video Cropper service configuration

Clean configuration class using shared config_env utilities.
All configuration variables are loaded from environment variables.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

# Import _shared modules using importlib to avoid path conflicts
_config_dir = Path(__file__).parent  # config/
_service_dir = _config_dir.parent  # 01_video-cropper/
_acquisition_dir = _service_dir.parent  # acquisition/
_py_dir = _acquisition_dir.parent  # etls/python/
_shared_dir = _py_dir / "_shared"  # etls/python/_shared/

import importlib.util

_config_env_spec = importlib.util.spec_from_file_location(
    "config_env", _shared_dir / "utils" / "config_env.py"
)
_config_env = importlib.util.module_from_spec(_config_env_spec)
_config_env_spec.loader.exec_module(_config_env)

ConfigurationError = _config_env.ConfigurationError
get_required = _config_env.get_required
get_int = _config_env.get_int
get_float = _config_env.get_float
load_env_file = _config_env.load_env_file


class ServiceConfig:
    """Configuration for the Video Cropper service."""

    def __init__(self) -> None:
        # Try to load .env file from config directory
        env_file = Path(__file__).parent / ".env"
        if env_file.exists():
            load_env_file(env_file)

        # Processing Configuration
        self.tmp_dir = Path(get_required("TMP_DIR"))

        # S3 Configuration
        self.aws_access_key_id = get_required("AWS_ACCESS_KEY_ID")
        self.aws_secret_access_key = get_required("AWS_SECRET_ACCESS_KEY")
        self.s3_region = get_required("AWS_REGION")
        self.s3_input_bucket = get_required("S3_INPUT_BUCKET")
        self.s3_output_bucket = get_required("S3_OUTPUT_BUCKET")

        # RabbitMQ connection
        self.rabbitmq_host = get_required("RABBITMQ_HOST")
        self.rabbitmq_vhost = get_required("RABBITMQ_VHOST")
        self.rabbitmq_protocol = get_required("RABBITMQ_PROTOCOL")
        self.rabbitmq_port = get_int("RABBITMQ_PORT")
        self.rabbitmq_username = get_required("RABBITMQ_USERNAME")
        self.rabbitmq_password = get_required("RABBITMQ_PASSWORD")
        # RabbitMQ queues
        self.rabbitmq_queue_name = get_required("RABBITMQ_QUEUE_NAME")
        self.rabbitmq_dlq_exchange_name = get_required("RABBITMQ_DLQ_EXCHANGE_NAME")
        self.rabbitmq_dlq_exchange_routing_key = get_required(
            "RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY"
        )
        self.rabbitmq_next_queue_exchange_name = get_required(
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME"
        )
        self.rabbitmq_next_queue_exchange_routing_key = get_required(
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY"
        )
        self.rabbitmq_max_retries = get_int("RABBITMQ_MAX_RETRIES")
        self.rabbitmq_retry_ttl_base = get_int("RABBITMQ_RETRY_BACKOFF_BASE")
        self.rabbitmq_retry_ttl_multiplier = get_int("RABBITMQ_RETRY_TTL_MULTIPLIER")
        self.rabbitmq_retry_ttl_max = get_int("RABBITMQ_RETRY_TTL_MAX")

        # Video Crop Configuration
        self.crop_probes = get_int("ORN_CROP_PROBES")
        self.crop_clip_secs = get_int("ORN_CROP_CLIP_SECS")
        self.crop_safe_margin = get_int("ORN_CROP_SAFE_MARGIN")
        self.crop_detect_args = get_required("ORN_CROP_CROPDETECT")
        self.crop_min_ratio = float(get_required("ORN_MIN_CROP_RATIO"))
        self.crop_downscale = float(get_required("ORN_DOWNSCALE"))
        self.crop_hwaccel = get_required("ORN_CROP_HWACCEL")
        self.crop_encoder = get_required("ORN_CROP_ENCODER")
        self.crop_preset = get_required("ORN_CROP_PRESET")
        self.crop_tune = get_required("ORN_CROP_TUNE")
        self.crop_cq = get_int("ORN_CROP_CQ")
        self.crop_min_crop_ratio = get_float("ORN_MIN_CROP_RATIO")

        # Logging
        self.log_level = get_required("LOG_LEVEL")

        # Validate configuration after loading
        self._validate_configuration()

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> ServiceConfig:
        """Create configuration from environment variables.

        Args:
            env_file: Optional path to .env file to load

        Returns:
            ServiceConfig instance

        Raises:
            ConfigurationError: If required configuration is missing
        """
        # Load .env file if provided
        if env_file:
            loaded_path = load_env_file(env_file)
            if loaded_path:
                print(f"Loaded configuration from: {loaded_path}")

        return cls()

    def _validate_configuration(self) -> None:
        """Validate configuration values after loading.

        Raises:
            ConfigurationError: If validation fails
        """
        errors = []

        # Validate S3 buckets
        if not self.s3_input_bucket or not self.s3_output_bucket:
            errors.append("S3 input and output buckets must be specified")

        # Validate crop parameters
        if self.crop_probes <= 0:
            errors.append("Crop probes must be positive")
        if self.crop_clip_secs <= 0:
            errors.append("Crop clip seconds must be positive")
        if self.crop_safe_margin < 0:
            errors.append("Crop safe margin must be non-negative")
        if not (0.0 <= self.crop_min_ratio <= 1.0):
            errors.append("Crop minimum ratio must be between 0.0 and 1.0")
        if not (0.1 <= self.crop_downscale <= 1.0):
            errors.append("Crop downscale must be between 0.1 and 1.0")
        if not (0 <= self.crop_cq <= 51):
            errors.append("Crop CQ must be between 0 and 51")

        # Validate RabbitMQ settings
        if self.rabbitmq_port <= 0 or self.rabbitmq_port > 65535:
            errors.append("RabbitMQ port must be between 1 and 65535")
        if self.rabbitmq_max_retries < 0:
            errors.append("Max retries must be non-negative")

        # Validate log level
        valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if self.log_level.upper() not in valid_log_levels:
            errors.append(f"Log level must be one of: {', '.join(valid_log_levels)}")

        # Validate tmp directory
        if not self.tmp_dir.exists():
            try:
                self.tmp_dir.mkdir(parents=True, exist_ok=True)
            except (OSError, PermissionError) as e:
                errors.append(f"Cannot create temp directory {self.tmp_dir}: {e}")

        if errors:
            raise ConfigurationError(
                f"Configuration validation failed: {'; '.join(errors)}"
            )

    def get_health_info(self) -> dict:
        """Get configuration health information.

        Returns:
            Dictionary with configuration health status
        """
        return {
            "config_loaded": True,
            "s3_buckets_configured": bool(
                self.s3_input_bucket and self.s3_output_bucket
            ),
            "rabbitmq_configured": bool(
                self.rabbitmq_host and self.rabbitmq_queue_name
            ),
            "tmp_dir_writable": self.tmp_dir.exists()
            and os.access(self.tmp_dir, os.W_OK),
            "timeouts_configured": all(
                [
                    self.crop_detect_timeout > 0,
                    self.crop_encode_timeout > 0,
                    self.s3_operation_timeout > 0,
                ]
            ),
        }

    def validate(self) -> None:
        """Validate the configuration.

        Raises:
            ConfigurationError: If configuration is invalid
        """
        # Check that tmp_dir exists or can be created
        tmp_path = Path(self.tmp_dir)
        if not tmp_path.exists():
            try:
                tmp_path.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                raise ConfigurationError(
                    f"Cannot create tmp_dir {self.tmp_dir}: {e}"
                ) from e

        # Validate log level
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if self.log_level not in valid_levels:
            raise ConfigurationError(
                f"Invalid log level: {self.log_level}. "
                f"Must be one of: {', '.join(sorted(valid_levels))}"
            )

        # Validate retry configuration
        if self.rabbitmq_max_retries < 0:
            raise ConfigurationError("rabbitmq_max_retries must be >= 0")

        if self.rabbitmq_retry_ttl_base <= 0:
            raise ConfigurationError("rabbitmq_retry_ttl_base must be > 0")

        if self.rabbitmq_retry_ttl_multiplier <= 0:
            raise ConfigurationError("rabbitmq_retry_ttl_multiplier must be > 0")

        if self.rabbitmq_retry_ttl_max <= 0:
            raise ConfigurationError("rabbitmq_retry_ttl_max must be > 0")

        # Validate crop configuration
        if self.crop_clip_secs <= 0:
            raise ConfigurationError("crop_clip_secs must be > 0")

        if self.crop_safe_margin < 0:
            raise ConfigurationError("crop_safe_margin must be >= 0")

        if self.crop_cq < 0 or self.crop_cq > 51:
            raise ConfigurationError("crop_cq must be between 0 and 51")

        # Validate timeouts
        if self.crop_detect_timeout <= 0:
            raise ConfigurationError("crop_detect_timeout must be > 0")

        if self.crop_encode_timeout <= 0:
            raise ConfigurationError("crop_encode_timeout must be > 0")

        if self.s3_operation_timeout <= 0:
            raise ConfigurationError("s3_operation_timeout must be > 0")

    def __repr__(self) -> str:
        """String representation of config (without sensitive data)."""
        return (
            f"ServiceConfig("
            f"rabbitmq_host='{self.rabbitmq_host}', "
            f"rabbitmq_port={self.rabbitmq_port}, "
            f"rabbitmq_queue_name='{self.rabbitmq_queue_name}', "
            f"s3_region='{self.s3_region}', "
            f"s3_input_bucket='{self.s3_input_bucket}', "
            f"s3_output_bucket='{self.s3_output_bucket}', "
            f"log_level='{self.log_level}'"
            f")"
        )
