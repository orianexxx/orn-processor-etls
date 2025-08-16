
from __future__ import annotations

import os
import sys as _sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

__all__ = ["ServiceConfig", "ConfigurationError"]

# Ensure shared utils are importable (etls/utils/py)
_config_dir = Path(__file__).parent
_etls_root = _config_dir.parent.parent
_repo_root = _etls_root.parent
_candidate_utils = [
    _etls_root / "utils" / "py",
    _repo_root / "etls" / "utils" / "py",

    _repo_root / "utils" / "py",
]
for _p in _candidate_utils:
    if _p.exists():
        _sys.path.insert(0, str(_p))
        break

from config_env import (  # type: ignore E402
    ConfigurationError,
    get_required as _get_required,
    get_int as _get_int,
    get_float as _get_float,
    get_bool as _get_bool,
    get_enum as _get_enum,
)


@dataclass
class ServiceConfig:
    # Temp
    tmp_dir: Path
    crop_tmp_dir: Path

    # S3 / AWS
    s3_region: str
    aws_access_key_id: str
    aws_secret_access_key: str
    s3_input_bucket: str
    s3_output_bucket: str
    s3_endpoint_url: Optional[str] = None

    # RabbitMQ connection/queues
    rabbitmq_host: str
    rabbitmq_port: int
    rabbitmq_username: str
    rabbitmq_password: str
    rabbitmq_vhost: str
    rabbitmq_protocol: str
    rabbitmq_queue_name: str
    rabbitmq_dlq_exchange_name: str
    rabbitmq_dlq_exchange_routing_key: str
    rabbitmq_next_queue_exchange_name: str
    rabbitmq_next_queue_exchange_routing_key: str
    rabbitmq_enable_dlq: bool
    rabbitmq_max_retries: int
    rabbitmq_retry_ttl_base: int
    rabbitmq_retry_ttl_multiplier: float
    rabbitmq_retry_ttl_max: int
    rabbitmq_permanent_dlq_name: str

    # Crop detection / ffmpeg
    crop_probes: int
    crop_clip_secs: int
    crop_safe_margin: int
    crop_hwaccel: Optional[str]
    crop_detect_args: str
    crop_encoder: str
    crop_preset: str
    crop_tune: str
    crop_cq: int

    # Health / metrics / logging
    health_check_port: int
    metrics_enabled: bool
    log_level: str

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "ServiceConfig":
        # Load .env if provided
        if env_file is not None:
            if not isinstance(env_file, Path):
                env_file = Path(env_file)
            if env_file.exists():
                load_dotenv(env_file)

        # TMP
        tmp_dir = Path(os.getenv("TMP_DIR", "/tmp"))
        crop_tmp_dir = Path(os.getenv("CROP_TMP_DIR") or tmp_dir)

        # S3 / AWS (require buckets and credentials unless running with IAM)
        s3_region = os.getenv("AWS_REGION", os.getenv("S3_REGION", "us-east-1"))
        aws_access_key_id = _get_required("AWS_ACCESS_KEY_ID")
        aws_secret_access_key = _get_required("AWS_SECRET_ACCESS_KEY")
        s3_input_bucket = _get_required("S3_INPUT_BUCKET")
        s3_output_bucket = _get_required("S3_OUTPUT_BUCKET")
        # Allow multiple common aliases for endpoint URL
        s3_endpoint_url = (
            os.getenv("S3_ENDPOINT_URL")
            or os.getenv("AWS_S3_ENDPOINT_URL")
            or os.getenv("AWS_S3_ENDPOINT")
            or os.getenv("AWS_ENDPOINT_URL_S3")
            or None
        )

        # RabbitMQ (require full connection + routing configuration)
        rabbitmq_host = _get_required("RABBITMQ_HOST")
        rabbitmq_port = _get_int("RABBITMQ_PORT")
        rabbitmq_username = _get_required("RABBITMQ_USERNAME")
        rabbitmq_password = _get_required("RABBITMQ_PASSWORD")
        rabbitmq_vhost = os.getenv("RABBITMQ_VHOST", "/")
        rabbitmq_protocol = _get_enum("RABBITMQ_PROTOCOL", {"amqp", "amqps"}, "amqp")
        rabbitmq_queue_name = _get_required("RABBITMQ_QUEUE_NAME")
        rabbitmq_dlq_exchange_name = _get_required("RABBITMQ_DLQ_EXCHANGE_NAME")
        rabbitmq_dlq_exchange_routing_key = _get_required("RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY")
        rabbitmq_next_queue_exchange_name = _get_required("RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME")
        rabbitmq_next_queue_exchange_routing_key = _get_required("RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY")

        rabbitmq_enable_dlq = _get_bool("DLQ_ENABLED", True)
        rabbitmq_max_retries = _get_int("MAX_RETRIES", 0)
        # Convert seconds -> milliseconds for client TTLs
        retry_backoff_base_secs = _get_int("RETRY_BACKOFF_BASE", 60)
        rabbitmq_retry_ttl_base = retry_backoff_base_secs * 1000
        rabbitmq_retry_ttl_multiplier = _get_float("RETRY_BACKOFF_MULTIPLIER", 2.0)
        rabbitmq_retry_ttl_max = _get_int("RETRY_BACKOFF_MAX", 3600000)
        rabbitmq_permanent_dlq_name = os.getenv("PERMANENT_DLQ_NAME", f"{rabbitmq_queue_name}.permanent-dlq")

        # Crop / ffmpeg
        crop_probes = _get_int("ORN_CROP_PROBES", 5)
        crop_clip_secs = _get_int("ORN_CROP_CLIP_SECS", 5)
        crop_safe_margin = _get_int("ORN_CROP_SAFE_MARGIN", 4)
        crop_hwaccel = os.getenv("ORN_CROP_HWACCEL") or None
        crop_detect_args = os.getenv("ORN_CROP_DETECT_ARGS", "24:16:0")
        crop_encoder = os.getenv("ORN_CROP_ENCODER", "libx264")
        crop_preset = os.getenv("ORN_CROP_PRESET", "medium")
        crop_tune = os.getenv("ORN_CROP_TUNE", "film")
        crop_cq = _get_int("ORN_CROP_CQ", 23)

        # Health / metrics / logging
        health_check_port = _get_int("HEALTH_CHECK_PORT", 8080)
        metrics_enabled = _get_bool("METRICS_ENABLED", True)
        log_level = os.getenv("LOG_LEVEL", "INFO").upper()

        cfg = cls(
            tmp_dir=tmp_dir,
            crop_tmp_dir=crop_tmp_dir,
            s3_region=s3_region,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            s3_input_bucket=s3_input_bucket,
            s3_output_bucket=s3_output_bucket,
            s3_endpoint_url=s3_endpoint_url,
            rabbitmq_host=rabbitmq_host,
            rabbitmq_port=rabbitmq_port,
            rabbitmq_username=rabbitmq_username,
            rabbitmq_password=rabbitmq_password,
            rabbitmq_vhost=rabbitmq_vhost,
            rabbitmq_protocol=rabbitmq_protocol,
            rabbitmq_queue_name=rabbitmq_queue_name,
            rabbitmq_dlq_exchange_name=rabbitmq_dlq_exchange_name,
            rabbitmq_dlq_exchange_routing_key=rabbitmq_dlq_exchange_routing_key,
            rabbitmq_next_queue_exchange_name=rabbitmq_next_queue_exchange_name,
            rabbitmq_next_queue_exchange_routing_key=rabbitmq_next_queue_exchange_routing_key,
            rabbitmq_enable_dlq=rabbitmq_enable_dlq,
            rabbitmq_max_retries=rabbitmq_max_retries,
            rabbitmq_retry_ttl_base=rabbitmq_retry_ttl_base,
            rabbitmq_retry_ttl_multiplier=rabbitmq_retry_ttl_multiplier,
            rabbitmq_retry_ttl_max=rabbitmq_retry_ttl_max,
            rabbitmq_permanent_dlq_name=rabbitmq_permanent_dlq_name,
            crop_probes=crop_probes,
            crop_clip_secs=crop_clip_secs,
            crop_safe_margin=crop_safe_margin,
            crop_hwaccel=crop_hwaccel,
            crop_detect_args=crop_detect_args,
            crop_encoder=crop_encoder,
            crop_preset=crop_preset,
            crop_tune=crop_tune,
            crop_cq=crop_cq,
            health_check_port=health_check_port,
            metrics_enabled=metrics_enabled,
            log_level=log_level,
        )

        cfg.validate()
        return cfg

    def validate(self) -> None:
        errors = []

        # RabbitMQ
        if self.rabbitmq_port <= 0 or self.rabbitmq_port > 65535:
            errors.append("RABBITMQ_PORT must be between 1 and 65535")
        if self.rabbitmq_protocol not in {"amqp", "amqps"}:
            errors.append("RABBITMQ_PROTOCOL must be 'amqp' or 'amqps'")

        # Crop constraints
        if self.crop_clip_secs <= 0:
            errors.append("ORN_CROP_CLIP_SECS must be positive")
        if self.crop_cq < 0 or self.crop_cq > 51:
            errors.append("ORN_CROP_CQ must be between 0 and 51")
        if self.crop_safe_margin < 0:
            errors.append("ORN_CROP_SAFE_MARGIN must be non-negative")

        # Health
        if self.health_check_port <= 0 or self.health_check_port > 65535:
            errors.append("HEALTH_CHECK_PORT must be between 1 and 65535")

        # Logging
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            errors.append("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL")

        if errors:
            raise ConfigurationError("Configuration validation failed:\n  - " + "\n  - ".join(errors))

    def to_safe_dict(self) -> dict:
        """Return a dict suitable for logging with secrets masked."""
        d = self.__dict__.copy()
        secret = d.get("aws_secret_access_key")
        if isinstance(secret, str) and secret:
            d["aws_secret_access_key"] = "***" + secret[-4:]
        return d
