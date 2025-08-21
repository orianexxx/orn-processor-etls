"""Frames → Embeddings ETL service entry point.

Consumes RabbitMQ messages, downloads frames from S3, computes embeddings using
the shared image-to-embeddings processor, and upserts them into Qdrant.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, List

from qdrant_client import QdrantClient
from qdrant_client.http.models import PointStruct

from config.config import ServiceConfig

# Add shared modules to path
_current_dir = Path(__file__).parent
_shared_dir = _current_dir.parent.parent / "_shared"
sys.path.insert(0, str(_shared_dir))

# Import shared components
from clients.s3_client import S3Client
from utils.json_storage import JsonStorage
from utils.qdrant_utils import ensure_collection, upsert_points
from clients.rabbitmq_client import RabbitMQClient

# Import refactored embedding job functions
from src.embedding_job import (
    build_frames_prefix,
    list_frame_keys_with_sizes,
    download_frames,
    compute_embeddings,
    prepare_qdrant_points,
    cleanup_local_frames,
)


def setup_logging(level: str) -> None:
    """Setup logging configuration."""
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def create_s3_client(cfg: ServiceConfig) -> S3Client:
    """Create S3 client from configuration."""
    return S3Client(
        bucket_name=cfg.s3_frames_bucket,
        region=cfg.aws_region,
        endpoint_url=cfg.s3_endpoint_url,
        access_key=cfg.aws_access_key,
        secret_key=cfg.aws_secret_key,
    )


def handle_message(
    cfg: ServiceConfig, storage: JsonStorage, s3_client: S3Client, message: Any
) -> None:
    """Handle a single message for frame embedding processing."""
    # Accept parsed dict or list (client passes parsed JSON already)
    if isinstance(message, list):
        # Process items sequentially
        for item in message:
            handle_message(cfg, storage, s3_client, item)
        return

    if not isinstance(message, dict):
        raise ValueError("Invalid message type; expected object or array")

    platform = (message.get("platform") or "").strip()
    code = (message.get("code") or "").strip()
    job_id: Optional[str] = message.get("job_id")

    if not platform or not code:
        raise ValueError("platform and code are required in message")

    logging.info(f"Processing video: platform={platform}, code={code}")

    # Create or update video entry and get deterministic UUID
    video_id = storage.add_video(platform, code, {"job_id": job_id} if job_id else None)
    logging.info(f"Video UUID: {video_id}")

    # Build canonical S3 prefix and list frames
    prefix = build_frames_prefix(platform, code)
    frames_with_sizes = list_frame_keys_with_sizes(
        s3_client, cfg.s3_frames_bucket, prefix
    )
    keys = [k for k, _ in frames_with_sizes]
    size_by_key = {k: sz for k, sz in frames_with_sizes}

    if not keys:
        logging.warning("No frames found under prefix %s", prefix)
        return

    logging.info(f"Found {len(keys)} frames to process")

    # Download frames locally
    local_paths = download_frames(
        s3_client, cfg.s3_frames_bucket, keys, cfg.frames_tmp_dir
    )

    if not local_paths:
        logging.warning("No frames could be downloaded for %s/%s", platform, code)
        return

    try:
        # Compute embeddings using shared processor
        logging.info(f"Computing embeddings on {cfg.model_device}...")
        embedding_results = compute_embeddings(
            frame_paths=local_paths,
            model_name=cfg.model_name,
            model_device=cfg.model_device,
            model_batch_size=cfg.model_batch_size,
            embedding_dim=cfg.embedding_dimension,
        )

        if not embedding_results:
            logging.warning("No embeddings generated for %s/%s", platform, code)
            return

        # Prepare Qdrant points with video_id reference
        points = prepare_qdrant_points(
            video_id, platform, code, job_id, embedding_results
        )

        if not points:
            logging.warning("No valid points generated for %s/%s", platform, code)
            return

        # Normalize payload path to S3 key and set created_at
        created_ts = int(time.time())
        for p in points:
            try:
                local_path = (
                    Path(p["payload"]["path"])
                    if isinstance(p["payload"].get("path"), str)
                    else None
                )
                if local_path:
                    rel = str(local_path.relative_to(cfg.frames_tmp_dir))
                    p["payload"]["path"] = rel
            except Exception:
                pass
            p["payload"]["created_at"] = created_ts

        logging.info(f"Generated {len(points)} frame embeddings")

        # Store frame metadata in JSON
        storage.add_frames(video_id, platform, code, points)
        logging.info(f"Stored {len(points)} frame entries in JSON storage")

        # Upsert to Qdrant
        try:
            client = QdrantClient(
                url=cfg.qdrant_url,
                api_key=cfg.qdrant_api_key,
                prefer_grpc=cfg.qdrant_prefer_grpc,
                timeout=cfg.qdrant_timeout_seconds,
            )

            # Ensure collections exist
            ensure_collection(client, cfg.qdrant_collection, cfg.embedding_dimension)
            ensure_collection(client, cfg.watched_videos_collection, 512)

            # Aggregate video-level metadata
            num_frames = len(points)
            duration_seconds: Optional[float] = None
            try:
                secs = [
                    p["payload"].get("frame_second")
                    for p in points
                    if p["payload"].get("frame_second") is not None
                ]
                if secs:
                    duration_seconds = float(max(secs))
            except Exception:
                duration_seconds = None

            total_size_bytes = 0
            try:
                for p in points:
                    k = p["payload"].get("path")
                    if isinstance(k, str):
                        total_size_bytes += int(size_by_key.get(k, 0))
            except Exception:
                pass

            # Persist aggregate stats in local JSON
            storage.update_video_stats(
                video_id,
                number_of_frames=num_frames,
                duration_seconds=duration_seconds,
                size_bytes=total_size_bytes,
            )

            # Create video metadata point for watched_videos collection
            video_payload: Dict[str, Any] = {
                "id": video_id,
                "platform": platform,
                "video_code": code,
                "created_at": created_ts,
                "number_of_frames": num_frames,
                "duration_seconds": duration_seconds,
                "size_bytes": total_size_bytes,
            }
            if job_id:
                video_payload["job_id"] = job_id

            # Use zero vector for video metadata (videos collection is just for metadata)
            zero_vec = [0.0] * 512
            client.upsert(
                collection_name=cfg.watched_videos_collection,
                points=[
                    PointStruct(id=video_id, vector=zero_vec, payload=video_payload)
                ],
                wait=getattr(cfg, "qdrant_wait_upsert", True),
            )

            # Upsert frame embeddings using shared utility
            upsert_points(
                client,
                cfg.qdrant_collection,
                points,
                max_batch=getattr(cfg, "qdrant_upsert_max_batch", 128),
                retries=getattr(cfg, "qdrant_request_retries", 3),
                backoff=getattr(cfg, "qdrant_retry_backoff_seconds", 0.5),
                wait=getattr(cfg, "qdrant_wait_upsert", True),
            )

            logging.info(
                f"Upserted {len(points)} frame embeddings to Qdrant for {platform}/{code}"
            )

        except Exception as e:
            logging.error(
                f"Failed to upsert to Qdrant: {e}. Frame data still saved locally."
            )

    finally:
        # Always cleanup downloaded frames
        cleanup_local_frames(local_paths)


def run_service() -> None:
    """Main service runner."""
    cfg = ServiceConfig.from_env()
    setup_logging(cfg.log_level)
    logging.info(
        "Qdrant URL configured: %s (api_key=%s)",
        cfg.qdrant_url,
        "set" if cfg.qdrant_api_key else "not set",
    )

    # Initialize JSON storage
    storage = JsonStorage(Path("./qdrant"))
    logging.info(f"Initialized JSON storage at ./qdrant")

    # Initialize S3 client
    s3_client = create_s3_client(cfg)
    logging.info(f"Initialized S3 client for bucket: {cfg.s3_frames_bucket}")

    # Log device info
    import torch

    if cfg.model_device == "auto":
        if torch.cuda.is_available():
            logging.info(f"GPU available: {torch.cuda.get_device_name(0)}")
        else:
            logging.info("Running on CPU (no GPU available)")
    else:
        logging.info(f"Device configured: {cfg.model_device}")

    # Initialize RabbitMQ client
    mq_client = RabbitMQClient(
        host=cfg.mq_host,
        port=cfg.mq_port,
        username=cfg.mq_user,
        password=cfg.mq_pass,
        virtual_host=getattr(cfg, "mq_vhost", "/"),
    )

    if not mq_client.connect():
        logging.critical("Failed to connect to RabbitMQ")
        sys.exit(1)

    processed = 0

    def _on_message(data: Any) -> None:
        nonlocal processed
        handle_message(cfg, storage, s3_client, data)
        processed += 1
        if processed >= cfg.job_message_limit:
            raise KeyboardInterrupt("Message limit reached")

    logging.info(
        "Frames→Embeddings service started. Waiting for messages on '%s'...",
        cfg.rabbitmq_queue_name,
    )

    try:
        mq_client.consume_messages(
            queue_name=cfg.rabbitmq_queue_name,
            callback=_on_message,
            auto_ack=True,
        )
    except KeyboardInterrupt as e:
        if "Message limit reached" in str(e):
            logging.info(
                "Processed job_message_limit=%d. Exiting.", cfg.job_message_limit
            )
        else:
            logging.info("Service interrupted by user")
    except Exception as e:
        logging.error("Service error: %s", e)
        raise
    finally:
        try:
            mq_client.close()
        except Exception:
            pass


if __name__ == "__main__":
    run_service()
