"""config.py – configuration loader for video-to-frames ETL"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ServiceConfig:
    # Temp
    tmp_dir: Path

    # S3
    s3_region: str
    aws_access_key_id: Optional[str]
    aws_secret_access_key: Optional[str]
    s3_input_bucket: str
    s3_output_bucket: str

    # RabbitMQ
    rabbitmq_host: str
    rabbitmq_port: int
    rabbitmq_username: str
    rabbitmq_password: str
    rabbitmq_vhost: str
    rabbitmq_queue_name: str
    rabbitmq_dlq_exchange_name: str
    rabbitmq_dlq_exchange_routing_key: str
    rabbitmq_next_queue_exchange_name: str
    rabbitmq_next_queue_exchange_routing_key: str
    # DLQ
    rabbitmq_enable_dlq: bool
    rabbitmq_max_retries: int
    rabbitmq_retry_ttl_base: int
    rabbitmq_retry_ttl_multiplier: float
    rabbitmq_retry_ttl_max: int
    rabbitmq_permanent_dlq_name: str

    # Processing
    min_frames: int
    scene_thresh: float
    tolerance: int
    solid_min_dim: int
    solid_std_thresh: float
    max_workers: int

    # Options
    enable_dedup: bool
    extract_all_frames: bool
    frame_stride: int

    # Health/metrics
    health_check_port: int
    metrics_enabled: bool

    @staticmethod
    def _get_bool(name: str, default: bool) -> bool:
        v = os.getenv(name)
        if v is None:
            return default
        return v.strip().lower() in {"1", "true", "yes", "on"}

    @classmethod
    def from_env(cls) -> "ServiceConfig":
        tmp_dir = Path(os.getenv("TMP_DIR", "/tmp"))

        # Derive queue name early to build consistent DLQ defaults
        queue_name = os.getenv("RABBITMQ_QUEUE", "video-to-frames")
        next_queue_name = os.getenv("RABBITMQ_NEXT_QUEUE", "frames-to-embeddings")
        # Sanitize DLX env: avoid using shared 'dlx' which often lacks permissions
        dlx_env = os.getenv("DLQ_EXCHANGE")
        dlx_value = f"{queue_name}.dlx" if not dlx_env or dlx_env.strip().lower() == "dlx" else dlx_env

        return cls(
            tmp_dir=tmp_dir,
            # S3
            s3_region=os.getenv("AWS_REGION", os.getenv("S3_REGION", "us-east-1")),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            s3_input_bucket=os.getenv("S3_INPUT_BUCKET", "oriane-crops"),
            s3_output_bucket=os.getenv("S3_OUTPUT_BUCKET", "oriane-frames"),
            # MQ
            rabbitmq_host=os.getenv("RABBITMQ_HOST", "localhost"),
            rabbitmq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
            rabbitmq_username=os.getenv("RABBITMQ_USERNAME", "guest"),
            rabbitmq_password=os.getenv("RABBITMQ_PASSWORD", "guest"),
            rabbitmq_vhost=os.getenv("RABBITMQ_VHOST", "/"),
            rabbitmq_queue_name=os.getenv("RABBITMQ_QUEUE_NAME", "video-to-frames.q"),
            rabbitmq_dlq_exchange_name=os.getenv("RABBITMQ_DLQ_EXCHANGE_NAME", "video-to-frames.dlq"),
            rabbitmq_dlq_exchange_routing_key=os.getenv("RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY", "video-to-frames"),
            rabbitmq_next_queue_exchange_name=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME", "frames-to-embeddings.qx"),
            rabbitmq_next_queue_exchange_routing_key=os.getenv("RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY", "frames-to-embeddings"),
            rabbitmq_enable_dlq=cls._get_bool("DLQ_ENABLED", True),
            # Set to 0 to disable app-level retries (recommended)
            rabbitmq_max_retries=int(os.getenv("MAX_RETRIES", "0")),
            rabbitmq_retry_ttl_base=int(os.getenv("RETRY_BACKOFF_BASE", "60000")),
            rabbitmq_retry_ttl_multiplier=float(os.getenv("RETRY_BACKOFF_MULTIPLIER", "2.0")),
            rabbitmq_retry_ttl_max=int(os.getenv("RETRY_BACKOFF_MAX", "300000")),
            rabbitmq_permanent_dlq_name=os.getenv("PERMANENT_DLQ_NAME", f"{queue_name}.permanent-dlq"),
            # Processing
            min_frames=int(os.getenv("MIN_FRAMES", os.getenv("ORIANE_MIN_FRAMES", "5"))),
            scene_thresh=float(os.getenv("SCENE_THRESH", os.getenv("ORIANE_SCENE_THRESH", "0.12"))),
            tolerance=int(os.getenv("TOLERANCE", os.getenv("ORIANE_TOLERANCE", "30"))),
            solid_min_dim=int(os.getenv("SOLID_MIN_DIM", os.getenv("ORIANE_SOLID_MIN_DIM", "50"))),
            solid_std_thresh=float(os.getenv("SOLID_STD_THRESH", os.getenv("ORIANE_SOLID_STD_THRESH", "3.0"))),
            max_workers=int(os.getenv("MAX_WORKERS", os.getenv("ORIANE_MAX_WORKERS", "4"))),
            enable_dedup=cls._get_bool("ENABLE_DEDUP", False),
            extract_all_frames=cls._get_bool("EXTRACT_ALL_FRAMES", False),
            frame_stride=int(os.getenv("FRAME_STRIDE", "1")),
            # Health/metrics
            health_check_port=int(os.getenv("HEALTH_CHECK_PORT", "8081")),
            metrics_enabled=cls._get_bool("METRICS_ENABLED", True),
        )
