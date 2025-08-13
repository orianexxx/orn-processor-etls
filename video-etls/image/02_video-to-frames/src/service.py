"""service.py – Video-to-Frames service orchestration (02 ETL specific)

Consumes messages with {platform, code}, downloads cropped video from S3 input
bucket, extracts frames, optionally deduplicates, and uploads frames to S3
output bucket. Reuses shared logging and S3 path validation utilities.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.config import ServiceConfig
from src.scene_frame import SceneFrameProcessor
from src.deduplication import DeduplicationProcessor
from clients.rabbitmq_client import create_client as create_mq_client
from clients.s3_client import S3Client, S3FileNotFoundError
from logging_utils import StructuredLogger as CommonStructuredLogger
from s3_paths import validate_platform_code


PLATFORM_ID = "oriane"
SERVICE_ID = "video-to-frames"
SERVICE_VERSION = "1.0.0"


class StructuredLogger(CommonStructuredLogger):
    def __init__(self, name: str):
        super().__init__(name, platform=PLATFORM_ID, service=SERVICE_ID, version=SERVICE_VERSION)


def build_frame_key(platform: str, code: str, seq: int, ts: float) -> str:
    platform_s, code_s = validate_platform_code(platform, code)
    filename = f"{seq}_{ts:.2f}.png"
    return f"{platform_s}/{code_s}/{filename}"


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
    output_bucket: str,
) -> Dict[str, Any]:
    result: Dict[str, Any] = {"input": str(input_path), "status": "failed", "frames": [], "error": None}

    try:
        frames = processor.extract_frames(input_path, output_dir)
        if deduper:
            frames = deduper.remove_duplicates(sorted(frames))

        uploaded: List[str] = []
        seq = 1
        for frame_path in sorted(frames):
            try:
                ts = float(frame_path.stem.split("_")[1])
            except Exception:
                ts = 0.0
            key = build_frame_key(platform, code, seq, ts)
            s3_upload.upload_file(local_path=str(frame_path), bucket=output_bucket, key=key)
            uploaded.append(key)
            seq += 1
        result["frames"] = uploaded
        result["status"] = "success"
        logger.info("Frames uploaded", video_id=video_id, count=len(uploaded))
    except Exception as e:
        result["error"] = str(e)
        logger.error("Frame processing failed", video_id=video_id, error=str(e), traceback=traceback.format_exc())
    finally:
        for p in output_dir.glob("*.png"):
            try:
                p.unlink()
            except Exception:
                pass
    return result


def service_mode(config: ServiceConfig, message_limit: Optional[int] = None) -> None:
    logger = StructuredLogger("video-to-frames")
    logger.info("Initializing video-to-frames service", message_limit=message_limit)

    processor = SceneFrameProcessor(config)
    if not processor.is_available():
        logger.critical("ffmpeg not available")
        sys.exit(1)
    deduper = DeduplicationProcessor(config) if config.enable_dedup else None

    mq_client = create_mq_client(
        host=config.rabbitmq_host,
        protocol=getattr(config, "rabbitmq_protocol", None),
        virtual_host=getattr(config, "rabbitmq_vhost", "/"),
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=config.rabbitmq_queue,
        # Disable DLQ for this ETL to avoid losing messages when DLQ infra is not provisioned
        enable_dlq=False,
        dlq_name=config.rabbitmq_dlq_name,
        dlq_exchange=config.rabbitmq_dlq_exchange,
        max_retries=0,
        retry_ttl_base=config.rabbitmq_retry_ttl_base,
        retry_ttl_multiplier=config.rabbitmq_retry_ttl_multiplier,
        retry_ttl_max=config.rabbitmq_retry_ttl_max,
        permanent_dlq_name=config.rabbitmq_permanent_dlq_name,
    )

    # S3 clients
    try:
        s3_download = S3Client(
            bucket_name=config.s3_input_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=config.s3_input_bucket, purpose="downloads")
    except Exception as e:
        logger.critical("Failed to connect to S3 input bucket", error=str(e))
        sys.exit(1)

    try:
        s3_upload = S3Client(
            bucket_name=config.s3_output_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=config.s3_output_bucket, purpose="uploads")
    except Exception as e:
        logger.critical("Failed to connect to S3 output bucket", error=str(e))
        sys.exit(1)

    if not mq_client.connect():
        logger.critical("Failed to connect to RabbitMQ")
        sys.exit(1)

    messages_processed = 0

    def handle_message(message: Any) -> None:
        nonlocal messages_processed

        # Support both single-dict and batch (list of dicts)
        if isinstance(message, list):
            logger.info("Batch message received", batch_size=len(message))
            for item in message:
                try:
                    handle_message(item)
                except Exception as e:
                    logger.error("Failed to process item in batch", error=str(e))
                # Enforce message limit across batch items
                if message_limit and messages_processed >= message_limit:
                    raise KeyboardInterrupt("Message limit reached")
            return

        # Unwrap common wrappers that carry a list
        if isinstance(message, dict):
            for wrapper_key in ("items", "messages", "records", "batch"):
                inner = message.get(wrapper_key)
                if isinstance(inner, list):
                    return handle_message(inner)

        # Normalize string payloads
        if isinstance(message, str):
            try:
                parsed = json.loads(message)
                if isinstance(parsed, list):
                    return handle_message(parsed)
                if isinstance(parsed, dict):
                    message = parsed
                else:
                    message = {}
            except Exception:
                message = {}

        if not isinstance(message, dict):
            logger.error("Invalid message type", type=str(type(message)))
            return

        video_id = message.get("video_id", message.get("code", "unknown"))
        job_id = message.get("job_id")
        platform = message.get("platform")
        code = message.get("code")

        if not platform or not code:
            logger.error("Invalid message: expected { platform, code }", video_id=video_id)
            if config.rabbitmq_enable_dlq:
                mq_client.send_to_dlq(
                    data=message,
                    failure_reason="Missing platform/code",
                    retry_count=config.rabbitmq_max_retries,
                    original_error="Invalid message format",
                )
            messages_processed += 1
            return

        try:
            platform, code = validate_platform_code(platform, code)
        except Exception as e:
            logger.error("Invalid platform/code", video_id=video_id, error=str(e))
            if config.rabbitmq_enable_dlq:
                mq_client.send_to_dlq(
                    data=message,
                    failure_reason="Invalid platform/code",
                    retry_count=config.rabbitmq_max_retries,
                    original_error=str(e),
                )
            messages_processed += 1
            return

        # Prefer explicit cropped key if producer provided one; otherwise fall back
        explicit_key = None
        try:
            explicit_key = message.get("cropped_s3_key") or message.get("input_s3_key") or message.get("s3_key")
            if isinstance(explicit_key, str):
                explicit_key = explicit_key.strip().lstrip('/') or None
        except Exception:
            explicit_key = None

        default_key = f"{platform}/{code}/video.mp4"
        alt_processed_key = f"videos/processed/{platform}/{code}/{code}_cropped.mp4"

        # Build candidate keys to try in order
        candidate_keys = []
        if explicit_key:
            candidate_keys.append(explicit_key)
        candidate_keys.append(default_key)
        candidate_keys.append(alt_processed_key)

        # De-duplicate while preserving order
        seen = set()
        candidate_keys = [k for k in candidate_keys if not (k in seen or seen.add(k))]

        logger.info("Message received", video_id=video_id, job_id=job_id, platform=platform, code=code)

        local_path: Optional[Path] = None
        temp_dir: Optional[str] = None
        try:
            temp_dir = tempfile.mkdtemp(prefix=f"vtf_{video_id}_", dir=config.tmp_dir)
            tdir = Path(temp_dir)
            local_path = tdir / f"{video_id}_video.mp4"

            # Try candidates until one succeeds
            last_exc: Optional[Exception] = None
            actual_key: Optional[str] = None
            for cand in candidate_keys:
                try:
                    logger.info("Downloading video", key=cand, local=str(local_path))
                    s3_download.download_file(bucket=config.s3_input_bucket, key=cand, local_path=str(local_path))
                    actual_key = cand
                    break
                except S3FileNotFoundError as e:
                    last_exc = e
                    logger.warning("Source key not found, trying next", key=cand)
                    continue
                except Exception as e:
                    last_exc = e
                    logger.warning("Download attempt failed, trying next", key=cand, error=str(e))
                    continue

            if not actual_key:
                # Re-raise the last exception if all candidates failed
                if last_exc:
                    raise last_exc
                raise FileNotFoundError("No valid S3 key candidate could be downloaded")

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
                config.s3_output_bucket,
            )

            if res["status"] != "success":
                raise RuntimeError(res.get("error") or "Unknown frame processing error")

        except Exception as e:
            logger.error("Failed to process message", video_id=video_id, error=str(e), traceback=traceback.format_exc())
            # On failure, let DLQ policy handle via consumer retry (already acked in client)
            raise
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
        logger.info("Starting message consumption", queue=config.rabbitmq_queue)
        mq_client.consume_messages(handle_message)
    except KeyboardInterrupt as e:
        if "Message limit reached" in str(e):
            logger.info("Job completed successfully", messages_processed=messages_processed)
        else:
            logger.info("Service interrupted", messages_processed=messages_processed)
    except Exception as e:
        logger.error("Service error", error=str(e), traceback=traceback.format_exc())
        raise
    finally:
        mq_client.close()


