"""Service configuration for Frames → Embeddings ETL."""

from __future__ import annotations

import os
import sys as _sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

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
    get_log_level as _get_log_level,
    load_env_file as _load_env_file,
)


@dataclass
class ServiceConfig:
    # Fields without defaults must come first

    # Directories (required)
    tmp_dir: Path
    frames_tmp_dir: Path

    # S3 (required)
    aws_region: str
    s3_frames_bucket: str

    # RabbitMQ (required)
    mq_host: str
    mq_port: int
    mq_user: str
    mq_pass: str
    mq_vhost: str
    rabbitmq_queue_name: str
    rabbitmq_dlq_exchange_name: str
    rabbitmq_dlq_exchange_routing_key: str
    job_message_limit: int
    idle_timeout_seconds: float
    exit_on_idle: bool

    # Health/Logging (required)
    health_check_port: int
    log_level: str

    # Fields with defaults come last

    # S3 (optional)
    s3_endpoint_url: Optional[str] = None
    aws_access_key: Optional[str] = None
    aws_secret_key: Optional[str] = None

    # Qdrant (with defaults)
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: Optional[str] = None
    qdrant_collection: str = "watched_frames"
    watched_videos_collection: str = "watched_videos"
    embedding_dimension: int = 512
    qdrant_prefer_grpc: bool = False
    qdrant_timeout_seconds: float = 60.0
    qdrant_upsert_max_batch: int = 32
    qdrant_request_retries: int = 3
    qdrant_retry_backoff_seconds: float = 0.5
    qdrant_wait_upsert: bool = True

    # Model (with defaults)
    model_name: str = "jinaai/jina-clip-v2"
    model_device: str = "cpu"  # cpu, cuda, mps, or auto
    model_batch_size: int = 32

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "ServiceConfig":
        # Load .env if provided
        _load_env_file(env_file)

        tmp_dir = Path(os.getenv("TMP_DIR", "/tmp"))
        frames_tmp_dir = Path(os.getenv("FRAMES_TMP_DIR", "/tmp/oriane/frames"))

        # Resolve Qdrant URL with robust precedence and sanitization:
        # 1) If QDRANT_URL is explicitly set, use it
        # 2) Else, derive from QDRANT_HOST/SCHEME/PORT (sanitizing if host contains scheme or port)
        from urllib.parse import urlparse

        # Accept QDRANT_API_URL as an alias for QDRANT_URL
        explicit_url = os.getenv("QDRANT_URL") or os.getenv("QDRANT_API_URL")
        # Support QDRANT_HOST possibly containing a scheme and optional trailing slash
        q_host_env = (os.getenv("QDRANT_HOST") or "").strip()
        if q_host_env.endswith("/"):
            q_host_env = q_host_env[:-1]
        q_port_env = os.getenv("QDRANT_PORT") or os.getenv("QDRANT_HTTP_PORT")
        q_scheme_env = os.getenv("QDRANT_SCHEME")

        derived_qdrant_url = None
        if not explicit_url and q_host_env:
            # If host includes scheme, parse it
            if "://" in q_host_env:
                parsed = urlparse(q_host_env)
                host_only = parsed.hostname or ""
                parsed_port = parsed.port
                parsed_scheme = parsed.scheme or None
            else:
                host_only = q_host_env
                parsed_port = None
                parsed_scheme = None

            # Determine scheme
            if q_scheme_env:
                scheme = q_scheme_env
            elif parsed_scheme:
                scheme = parsed_scheme
            else:
                scheme = (
                    "http" if host_only in {"", "localhost", "127.0.0.1"} else "https"
                )

            # Determine port
            explicit_port = (
                q_port_env
                if (os.getenv("QDRANT_PORT") or os.getenv("QDRANT_HTTP_PORT"))
                else None
            )
            port = explicit_port or (str(parsed_port) if parsed_port else None)

            derived_qdrant_url = f"{scheme}://{host_only}:{port}"

        # Decide default prefer_grpc based on final URL if not explicitly set
        prefer_grpc_env = os.getenv("QDRANT_PREFER_GRPC")
        auto_prefer_grpc = False
        final_url = explicit_url or derived_qdrant_url or "http://localhost:6333"
        is_remote_https = False
        try:
            parsed_final = urlparse(final_url)
            _host = (parsed_final.hostname or "").lower()
            _scheme = (parsed_final.scheme or "http").lower()
            if not prefer_grpc_env:
                # Default to HTTP for remote HTTPS behind ingress
                auto_prefer_grpc = False
            is_remote_https = _scheme == "https" and _host not in {
                "",
                "localhost",
                "127.0.0.1",
            }
        except Exception:
            pass

        return cls(
            tmp_dir=tmp_dir,
            frames_tmp_dir=frames_tmp_dir,
            aws_region=os.getenv("AWS_REGION", "us-east-1"),
            s3_frames_bucket=_get_required("S3_FRAMES_BUCKET"),
            s3_endpoint_url=(
                os.getenv("S3_ENDPOINT_URL")
                or os.getenv("AWS_S3_ENDPOINT_URL")
                or os.getenv("AWS_S3_ENDPOINT")
                or os.getenv("AWS_ENDPOINT_URL_S3")
                or None
            ),
            aws_access_key=_get_required("AWS_ACCESS_KEY_ID"),
            aws_secret_key=_get_required("AWS_SECRET_ACCESS_KEY"),
            mq_host=_get_required("RABBITMQ_HOST"),
            mq_port=_get_int("RABBITMQ_PORT"),
            mq_user=_get_required("RABBITMQ_USERNAME"),
            mq_pass=_get_required("RABBITMQ_PASSWORD"),
            rabbitmq_queue_name=_get_required("RABBITMQ_QUEUE_NAME"),
            rabbitmq_dlq_exchange_name=_get_required("RABBITMQ_DLQ_EXCHANGE_NAME"),
            rabbitmq_dlq_exchange_routing_key=_get_required(
                "RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY"
            ),
            mq_vhost=os.getenv("RABBITMQ_VHOST", "/"),
            job_message_limit=_get_int("JOB_MESSAGE_LIMIT", 100),
            idle_timeout_seconds=_get_float("IDLE_TIMEOUT_SECONDS", 5.0),
            exit_on_idle=_get_bool("EXIT_ON_IDLE", True),
            qdrant_url=final_url,
            qdrant_api_key=os.getenv("QDRANT_API_KEY") or None,
            # Accept only the new names
            # Accept legacy alias QDRANT_COLLECTION for frames collection
            qdrant_collection=(
                os.getenv("QDRANT_FRAMES_COLLECTION")
                or os.getenv("QDRANT_COLLECTION")
                or "watched_frames"
            ),
            watched_videos_collection=os.getenv(
                "QDRANT_VIDEO_COLLECTION", "watched_videos"
            ),
            embedding_dimension=int(os.getenv("EMBEDDING_DIMENSION", "512")),
            qdrant_prefer_grpc=(
                auto_prefer_grpc
                if not prefer_grpc_env
                else (prefer_grpc_env.strip().lower() in {"1", "true", "yes", "on"})
            ),
            qdrant_timeout_seconds=float(
                os.getenv("QDRANT_TIMEOUT_SECONDS", os.getenv("QDRANT_TIMEOUT", "60.0"))
            ),
            qdrant_upsert_max_batch=int(os.getenv("QDRANT_UPSERT_MAX_BATCH", "32")),
            qdrant_request_retries=int(
                os.getenv("QDRANT_REQUEST_RETRIES", os.getenv("MAX_RETRIES", "3"))
            ),
            qdrant_retry_backoff_seconds=float(
                os.getenv(
                    "QDRANT_RETRY_BACKOFF_SECONDS",
                    os.getenv("RETRY_BACKOFF_BASE", "0.5"),
                )
            ),
            qdrant_wait_upsert=(
                os.getenv("QDRANT_WAIT_UPSERT", "").strip().lower()
                in {"1", "true", "yes", "on"}
                if os.getenv("QDRANT_WAIT_UPSERT") is not None
                else (not is_remote_https)
            ),
            model_name=os.getenv("MODEL_NAME", "jinaai/jina-clip-v2"),
            model_device=os.getenv("MODEL_DEVICE", "cpu"),
            model_batch_size=int(os.getenv("MODEL_BATCH_SIZE", "32")),
            health_check_port=_get_int("HEALTH_CHECK_PORT", 8080),
            log_level=_get_log_level("LOG_LEVEL", "INFO"),
        )
