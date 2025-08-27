"""Service configuration for Frames → Embeddings ETL."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Default .env location inside this service
DEFAULT_ENV_PATH = Path(__file__).resolve().parent / ".env"


@dataclass
class ServiceConfig:
    # Directories
    tmp_dir: Path
    frames_tmp_dir: Path

    # S3
    aws_region: str
    s3_frames_bucket: str
    s3_endpoint_url: Optional[str] = None
    aws_access_key: Optional[str] = None
    aws_secret_key: Optional[str] = None

    # RabbitMQ
    mq_host: str = "localhost"
    mq_port: int = 5672
    mq_user: str = "guest"
    mq_pass: str = "guest"
    mq_vhost: str = "/"
    rabbitmq_queue_name: str = "frames-to-embeddings"
    rabbitmq_dlq_exchange_name: str = "frames-to-embeddings.dlx"
    rabbitmq_dlq_exchange_routing_key: str = "frames-to-embeddings"
    job_message_limit: int = 100
    idle_timeout_seconds: float = 5.0
    exit_on_idle: bool = True

    # Qdrant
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

    # Model
    vision_model_name: str = "jinaai/jina-clip-v2"
    orn_onnx_vision_model_name: str = "orn_jina_clip_vision_only_model_fp16.onnx"
    orn_onnx_models_path: str = "/models/oriane/onnx"
    orn_trt_models_path: str = "/models/oriane/trt"

    # Huggingface
    hf_home: str = "/models"
    hf_hub_offline: bool = False

    # Health/Logging
    health_check_port: int = 8081
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> "ServiceConfig":
        # Load .env if exists
        chosen = env_file or DEFAULT_ENV_PATH
        if chosen.exists():
            load_dotenv(chosen)
        else:
            load_dotenv()  # current dir fallback

        # Also try to load shared RabbitMQ env from repo root (rabbit-mq/.env)
        try:
            # Walk up to find repo root containing 'rabbit-mq'
            here = Path(__file__).resolve()
            for parent in [here.parent, *here.parents]:
                candidate = parent.parent.parent.parent / "rabbit-mq" / ".env"
                if candidate.exists():
                    load_dotenv(candidate)
                    break
        except Exception:
            pass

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
                scheme = "http" if host_only in {"", "localhost", "127.0.0.1"} else "https"

            # Determine port
            explicit_port = q_port_env if (os.getenv("QDRANT_PORT") or os.getenv("QDRANT_HTTP_PORT")) else None
            port = explicit_port or (str(parsed_port) if parsed_port else None)

            derived_qdrant_url = f"{scheme}://{host_only}:{port}"

        # Decide default prefer_grpc based on final URL if not explicitly set
        prefer_grpc_env = os.getenv("QDRANT_PREFER_GRPC")
        auto_prefer_grpc = False
        final_url = (explicit_url or derived_qdrant_url or "http://localhost:6333")
        is_remote_https = False
        try:
            parsed_final = urlparse(final_url)
            _host = (parsed_final.hostname or "").lower()
            _scheme = (parsed_final.scheme or "http").lower()
            if not prefer_grpc_env:
                # Default to HTTP for remote HTTPS behind ingress
                auto_prefer_grpc = False
            is_remote_https = (_scheme == "https" and _host not in {"", "localhost", "127.0.0.1"})
        except Exception:
            pass

        return cls(
            tmp_dir=tmp_dir,
            frames_tmp_dir=frames_tmp_dir,
            aws_region=os.getenv("AWS_REGION", "us-east-1"),
            s3_frames_bucket=os.getenv("S3_FRAMES_BUCKET", "oriane-frames"),
            s3_endpoint_url=(
                os.getenv("S3_ENDPOINT_URL")
                or os.getenv("AWS_S3_ENDPOINT_URL")
                or os.getenv("AWS_S3_ENDPOINT")
                or os.getenv("AWS_ENDPOINT_URL_S3")
                or None
            ),
            aws_access_key=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            mq_host=os.getenv("RABBITMQ_HOST", os.getenv("RABBITMQ_DEFAULT_HOST", "localhost")),
            mq_port=int(os.getenv("RABBITMQ_PORT", "5672")),
            mq_user=os.getenv("RABBITMQ_USERNAME", os.getenv("RABBITMQ_DEFAULT_USER", "guest")),
            mq_pass=os.getenv("RABBITMQ_PASSWORD", os.getenv("RABBITMQ_DEFAULT_PASS", "guest")),
            rabbitmq_queue_name=os.getenv("RABBITMQ_QUEUE_NAME", "frames-to-embeddings.q"),
            rabbitmq_dlq_exchange_name=os.getenv("RABBITMQ_DLQ_EXCHANGE_NAME", "frames-to-embeddings.dlq"),
            rabbitmq_dlq_exchange_routing_key=os.getenv("RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY", "frames-to-embeddings"),
            mq_vhost=os.getenv("RABBITMQ_VHOST", "/"),
            job_message_limit=int(os.getenv("JOB_MESSAGE_LIMIT", "100")),
            idle_timeout_seconds=float(os.getenv("IDLE_TIMEOUT_SECONDS", "5.0")),
            exit_on_idle=(os.getenv("EXIT_ON_IDLE", "1").strip().lower() in {"1","true","yes","on"}),
            qdrant_url=final_url,
            qdrant_api_key=os.getenv("QDRANT_API_KEY") or None,
            # Accept only the new names
            # Accept legacy alias QDRANT_COLLECTION for frames collection
            qdrant_collection=(
                os.getenv("QDRANT_FRAMES_COLLECTION")
                or os.getenv("QDRANT_COLLECTION")
                or "watched_frames"
            ),
            watched_videos_collection=os.getenv("QDRANT_VIDEO_COLLECTION", "watched_videos"),
            embedding_dimension=int(os.getenv("EMBEDDING_DIMENSION", "512")),
            qdrant_prefer_grpc=(auto_prefer_grpc if not prefer_grpc_env else (prefer_grpc_env.strip().lower() in {"1","true","yes","on"})),
            qdrant_timeout_seconds=float(os.getenv("QDRANT_TIMEOUT_SECONDS", os.getenv("QDRANT_TIMEOUT", "60.0"))),
            qdrant_upsert_max_batch=int(os.getenv("QDRANT_UPSERT_MAX_BATCH", "32")),
            qdrant_request_retries=int(os.getenv("QDRANT_REQUEST_RETRIES", os.getenv("MAX_RETRIES", "3"))),
            qdrant_retry_backoff_seconds=float(os.getenv("QDRANT_RETRY_BACKOFF_SECONDS", os.getenv("RETRY_BACKOFF_BASE", "0.5"))),
            qdrant_wait_upsert=(os.getenv("QDRANT_WAIT_UPSERT", "").strip().lower() in {"1","true","yes","on"} if os.getenv("QDRANT_WAIT_UPSERT") is not None else (not is_remote_https)),
            vision_model_name=os.getenv("VISION_MODEL_NAME", "jinaai/jina-clip-v2"),
            orn_onnx_vision_model_name=os.getenv("ORN_ONNX_VISION_MODEL_NAME", "orn_jina_clip_vision_only_model_fp16.onnx"),
            orn_onnx_models_path=os.getenv("ORN_ONNX_MODELS_PATH", "/models/oriane/onnx"),
            orn_trt_models_path=os.getenv("ORN_TRT_MODELS_PATH", "/models/oriane/trt"),
            hf_home=os.getenv("HF_HOME", "/models"),
            hf_hub_offline=os.getenv("HF_HUB_OFFLINE", "0").strip() == "1",
            health_check_port=int(os.getenv("HEALTH_CHECK_PORT", "8080")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )
