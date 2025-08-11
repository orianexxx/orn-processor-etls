"""main.py – video-to-frames ETL service entry point

Consumes messages from RabbitMQ, downloads cropped videos from S3
(oriane-crops/<platform>/<code>/video.mp4), extracts frames, optionally
deduplicates them, and uploads frames to S3 (oriane-frames/<platform>/<code>/...).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, List

# Add project root and shared clients to sys.path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Prefer in-container clients at /app/clients
clients_path = Path("/app/clients")
if clients_path.exists():
    sys.path.insert(0, str(clients_path))
else:
    # Fallback for local development: video-etls/utils/py
    utils_path = project_root.parent.parent.parent / "utils" / "py"
    if utils_path.exists():
        sys.path.insert(0, str(utils_path))

from config.config import ServiceConfig
from src.core.scene_frame_clean import SceneFrameProcessor
from src.core.deduplication import DeduplicationProcessor
from src.services.health_server import HealthServer

# Import shared clients (RabbitMQ, S3)
try:
    from rabbitmq_client import create_client as create_mq_client  # type: ignore
    from s3_client import S3Client  # type: ignore
except ImportError:
    # Secondary fallback with package-style import (dev mode)
    from clients.rabbitmq_client import create_client as create_mq_client  # type: ignore
    from clients.s3_client import S3Client  # type: ignore

PLATFORM_ID = "oriane"
SERVICE_ID = "video-to-frames"
SERVICE_VERSION = "1.0.0"

VALID_PLATFORMS = {"youtube", "vimeo", "instagram", "tiktok", "facebook", "twitter", "custom"}
CODE_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
MAX_CODE_LENGTH = 100


class StructuredLogger:
    def __init__(self, name: str, platform: str = PLATFORM_ID, service: str = SERVICE_ID):
        self.logger = logging.getLogger(name)
        self.platform = platform
        self.service = service
        self.version = SERVICE_VERSION

    def _fmt(self, msg: str, **kw) -> str:
        ctx = {"platform": self.platform, "service": self.service, "version": self.version, **kw}
        ctx_str = " ".join([f"{k}={v}" for k, v in ctx.items() if v is not None])
        return f"[{ctx_str}] {msg}"

    def debug(self, msg: str, **kw):
        self.logger.debug(self._fmt(msg, **kw))

    def info(self, msg: str, **kw):
        self.logger.info(self._fmt(msg, **kw))

    def warning(self, msg: str, **kw):
        self.logger.warning(self._fmt(msg, **kw))

    def error(self, msg: str, **kw):
        self.logger.error(self._fmt(msg, **kw))

    def critical(self, msg: str, **kw):
        self.logger.critical(self._fmt(msg, **kw))


def sanitize_s3_key_component(component: str) -> str:
    if ".." in component or "/" in component or "\\" in component:
        raise ValueError("Invalid S3 key component: contains path traversal characters")
    component = component.strip()
    if not component:
        raise ValueError("S3 key component cannot be empty")
    return component


def validate_platform_code(platform: str, code: str) -> Tuple[str, str]:
    platform = platform.lower().strip()
    if platform not in VALID_PLATFORMS:
        raise ValueError(f"Invalid platform: {platform}")
    code = code.strip()
    if not code:
        raise ValueError("Code cannot be empty")
    if len(code) > MAX_CODE_LENGTH:
        raise ValueError(f"Code too long: {len(code)}")
    if not CODE_PATTERN.match(code):
        raise ValueError("Invalid code format")
    return sanitize_s3_key_component(platform), sanitize_s3_key_component(code)


def parse_platform_code_from_input_key(s3_key: str) -> Tuple[str, str]:
    s3_key = s3_key.strip("/")
    parts = s3_key.split("/")
    if len(parts) < 2:
        raise ValueError(f"Invalid S3 input path format: {s3_key}")
    platform = parts[0]
    code = parts[1]
    return validate_platform_code(platform, code)


def build_frame_key(platform: str, code: str, seq: int, ts: float) -> str:
    platform, code = validate_platform_code(platform, code)
    filename = f"{seq}_{ts:.2f}.png"
    return f"{platform}/{code}/{filename}"


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=getattr(logging, level.upper()), format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


def process_video(
    processor: SceneFrameProcessor,
    deduper: Optional[DeduplicationProcessor],
    input_path: Path,
    output_dir: Path,
    s3_upload: S3Client,
    platform: str,
    code: str,
    logger: StructuredLogger,
    video_id: str,
) -> Dict[str, Any]:
    result: Dict[str, Any] = {"input": str(input_path), "status": "failed", "frames": [], "error": None}

    try:
        frames = processor.extract_frames(input_path, output_dir)
        if deduper:
            frames = deduper.remove_duplicates(sorted(frames))

        uploaded: List[str] = []
        seq = 1
        for frame_path in sorted(frames):
            # Extract timestamp from filename suffix
            try:
                ts = float(frame_path.stem.split("_")[1])
            except Exception:
                ts = 0.0
            key = build_frame_key(platform, code, seq, ts)
            s3_upload.upload_file(local_path=str(frame_path), bucket=config.s3_output_bucket, key=key)
            uploaded.append(key)
            seq += 1
        result["frames"] = uploaded
        result["status"] = "success"
        logger.info("Frames uploaded", video_id=video_id, count=len(uploaded))
    except Exception as e:
        result["error"] = str(e)
        logger.error("Frame processing failed", video_id=video_id, error=str(e), traceback=traceback.format_exc())
    finally:
        # Cleanup frame files
        for p in output_dir.glob("*.png"):
            try:
                p.unlink()
            except Exception:
                pass
    return result


def service_mode(config: ServiceConfig, message_limit: Optional[int] = None) -> None:
    logger = StructuredLogger("video-to-frames")
    logger.info("Initializing video-to-frames service", message_limit=message_limit)

    # Start health server (lightweight)
    health = HealthServer(port=config.health_check_port)
    health.start()

    processor = SceneFrameProcessor(config)
    if not processor.is_available():
        logger.critical("ffmpeg not available")
        sys.exit(1)
    deduper = DeduplicationProcessor(config) if config.enable_dedup else None

    mq_client = create_mq_client(
        host=config.rabbitmq_host,
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=config.rabbitmq_queue,
        enable_dlq=config.rabbitmq_enable_dlq,
        dlq_name=config.rabbitmq_dlq_name,
        dlq_exchange=config.rabbitmq_dlq_exchange,
        max_retries=config.rabbitmq_max_retries,
        retry_ttl_base=config.rabbitmq_retry_ttl_base,
        retry_ttl_multiplier=config.rabbitmq_retry_ttl_multiplier,
        retry_ttl_max=config.rabbitmq_retry_ttl_max,
        permanent_dlq_name=config.rabbitmq_permanent_dlq_name,
        virtual_host=getattr(config, "rabbitmq_vhost", "/"),
    )

    # S3 clients
    try:
        s3_download = S3Client(
            bucket_name=config.s3_input_bucket,
            region=config.s3_region,
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=config.s3_input_bucket, purpose="downloads")
    except Exception as e:
        logger.critical("Failed to connect to S3 oriane-crops", error=str(e))
        sys.exit(1)

    try:
        s3_upload = S3Client(
            bucket_name=config.s3_output_bucket,
            region=config.s3_region,
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=config.s3_output_bucket, purpose="uploads")
    except Exception as e:
        logger.critical("Failed to connect to S3 oriane-frames", error=str(e))
        sys.exit(1)

    if not mq_client.connect():
        logger.critical("Failed to connect to RabbitMQ")
        sys.exit(1)

    messages_processed = 0

    def handle_message(message: Dict[str, Any]) -> None:
        nonlocal messages_processed
        video_id = message.get("video_id", "unknown")
        job_id = message.get("job_id")

        # Expect simple message: { platform, code }
        platform = message.get("platform")
        code = message.get("code")
        if not platform or not code:
            raise ValueError("Invalid message: expected { platform, code }")

        platform, code = validate_platform_code(platform, code)

        # Build input key in crops bucket
        download_key = f"{platform}/{code}/video.mp4"

        logger.info("Message received", video_id=video_id, job_id=job_id, platform=platform, code=code)

        local_path: Optional[Path] = None
        temp_dir: Optional[str] = None
        try:
            temp_dir = tempfile.mkdtemp(prefix=f"vtf_{video_id}_", dir=config.tmp_dir)
            tdir = Path(temp_dir)
            local_path = tdir / f"{video_id}_video.mp4"

            logger.info("Downloading video", key=download_key, local=str(local_path))
            s3_download.download_file(bucket=config.s3_input_bucket, key=download_key, local_path=str(local_path))

            out_dir = tdir / "frames"
            out_dir.mkdir(parents=True, exist_ok=True)

            res = process_video(
                processor,
                deduper,
                local_path,
                out_dir,
                s3_upload,
                platform,
                code,
                logger,
                video_id,
            )

            if res["status"] != "success":
                raise RuntimeError(res.get("error") or "Unknown frame processing error")

        finally:
            try:
                if local_path and local_path.exists():
                    local_path.unlink()
            except Exception:
                pass
            try:
                if temp_dir and Path(temp_dir).exists():
                    import shutil
                    shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass

        messages_processed += 1
        if message_limit and messages_processed >= message_limit:
            raise KeyboardInterrupt("Message limit reached")

    try:
        logger.info("Starting consumption", queue=config.rabbitmq_queue)
        mq_client.consume_messages(handle_message)
    except KeyboardInterrupt as e:
        if "Message limit reached" in str(e):
            logger.info("Job completed", processed=messages_processed)
        else:
            logger.info("Interrupted", processed=messages_processed)
    finally:
        mq_client.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-level", default=os.getenv("LOG_LEVEL", "INFO"))
    parser.add_argument("--message-limit", type=int, default=None)
    args = parser.parse_args()

    setup_logging(args.log_level)
    config = ServiceConfig.from_env()
    service_mode(config, message_limit=args.message_limit)


if __name__ == "__main__":
    main()
