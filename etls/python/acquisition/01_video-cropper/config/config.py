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


def get_required_with_prefix(name: str) -> str:
    """Get required environment variable, checking both ORN_ prefixed and non-prefixed versions."""
    # Special mapping for AWS S3 variables that have different ORN_ naming
    aws_s3_mapping = {
        "S3_INPUT_BUCKET": "ORN_AWS_S3_INPUT_BUCKET",
        "S3_OUTPUT_BUCKET": "ORN_AWS_S3_OUTPUT_BUCKET",
    }

    # Check if this is an AWS S3 variable that needs special mapping
    if name in aws_s3_mapping:
        special_name = aws_s3_mapping[name]
        value = os.getenv(special_name)
        if value is not None:
            return value

    # Try the standard ORN_ prefixed version
    orn_name = f"ORN_{name}"
    value = os.getenv(orn_name)
    if value is not None:
        return value

    # Fall back to non-prefixed version
    return get_required(name)


class ServiceConfig:
    """Configuration for the Video Cropper service."""

    def __init__(self) -> None:
        # Try to load .env file from config directory
        env_file = Path(__file__).parent / ".env"
        if env_file.exists():
            load_env_file(env_file)

        # Processing Configuration
        self.tmp_dir = Path(get_required_with_prefix("TMP_DIR"))

        # S3 Configuration
        self.aws_access_key_id = get_required_with_prefix("AWS_ACCESS_KEY_ID")
        self.aws_secret_access_key = get_required_with_prefix("AWS_SECRET_ACCESS_KEY")
        self.s3_region = get_required_with_prefix("AWS_REGION")
        self.s3_input_bucket = get_required_with_prefix("S3_INPUT_BUCKET")
        self.s3_output_bucket = get_required_with_prefix("S3_OUTPUT_BUCKET")

        # RabbitMQ connection
        self.rabbitmq_host = get_required_with_prefix("RABBITMQ_HOST")
        self.rabbitmq_vhost = get_required_with_prefix("RABBITMQ_VHOST")
        self.rabbitmq_protocol = get_required_with_prefix("RABBITMQ_PROTOCOL")
        # Handle port with prefix support
        if os.getenv("ORN_RABBITMQ_PORT"):
            self.rabbitmq_port = get_int("ORN_RABBITMQ_PORT")
        else:
            self.rabbitmq_port = get_int("RABBITMQ_PORT")
        self.rabbitmq_username = get_required_with_prefix("RABBITMQ_USERNAME")
        self.rabbitmq_password = get_required_with_prefix("RABBITMQ_PASSWORD")
        # RabbitMQ queues
        self.rabbitmq_queue_name = get_required_with_prefix("RABBITMQ_QUEUE_NAME")
        self.rabbitmq_dlq_exchange_name = get_required_with_prefix(
            "RABBITMQ_DLQ_EXCHANGE_NAME"
        )
        self.rabbitmq_dlq_exchange_routing_key = get_required_with_prefix(
            "RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY"
        )
        self.rabbitmq_next_queue_exchange_name = get_required_with_prefix(
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME"
        )
        self.rabbitmq_next_queue_exchange_routing_key = get_required_with_prefix(
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY"
        )
        # Handle RabbitMQ integers with prefix support
        self.rabbitmq_max_retries = (
            get_int("ORN_RABBITMQ_MAX_RETRIES")
            if os.getenv("ORN_RABBITMQ_MAX_RETRIES")
            else get_int("RABBITMQ_MAX_RETRIES")
        )
        self.rabbitmq_retry_ttl_base = (
            get_int("ORN_RABBITMQ_RETRY_BACKOFF_BASE")
            if os.getenv("ORN_RABBITMQ_RETRY_BACKOFF_BASE")
            else get_int("RABBITMQ_RETRY_BACKOFF_BASE")
        )
        self.rabbitmq_retry_ttl_multiplier = (
            get_int("ORN_RABBITMQ_RETRY_TTL_MULTIPLIER")
            if os.getenv("ORN_RABBITMQ_RETRY_TTL_MULTIPLIER")
            else get_int("RABBITMQ_RETRY_TTL_MULTIPLIER")
        )
        self.rabbitmq_retry_ttl_max = (
            get_int("ORN_RABBITMQ_RETRY_TTL_MAX")
            if os.getenv("ORN_RABBITMQ_RETRY_TTL_MAX")
            else get_int("RABBITMQ_RETRY_TTL_MAX")
        )
        self.rabbitmq_enable_dlq = True  # Always enable DLQ for production reliability

        # Video Crop Configuration - now handled by VideoCropperConfig
        # Keep only essential service-level config, processor config is separate

        # Logging
        self.log_level = get_required_with_prefix("LOG_LEVEL")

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

        # Crop parameters now validated by VideoCropperConfig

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

        # Crop configuration validation now handled by VideoCropperConfig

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
