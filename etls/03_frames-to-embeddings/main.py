"""Frames → Embeddings ETL service entry point.

Consumes RabbitMQ messages, downloads frames from S3, computes embeddings using the optimized ONNX/TensorRT processor, and upserts them into Qdrant.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, List
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from qdrant_client.http.exceptions import UnexpectedResponse

from config.config import ServiceConfig
from clients.rabbitmq_client import create_client as create_mq_client

from src.embedding_job import (
    S3FramesDownloader,
    build_frames_prefix,
    compute_embeddings,
    prepare_qdrant_points,
)
from src.embedding_processor import EmbeddingProcessor, EmbeddingConfig


# ----------------------------------------------------------------------------
# Logging setup
# ----------------------------------------------------------------------------


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


# ----------------------------------------------------------------------------
# Qdrant helpers
# ----------------------------------------------------------------------------


def ensure_collection(client: QdrantClient, collection: str, dim: int) -> None:
    try:
        client.get_collection(collection)
    except UnexpectedResponse:
        client.create_collection(
            collection_name=collection,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )


def upsert_points(
    client: QdrantClient,
    collection: str,
    points: List[Dict[str, Any]],
    *,
    max_batch: int = 128,
    retries: int = 3,
    backoff: float = 0.5,
    wait: bool = True,
) -> None:
    import time as _t

    if not points:
        return
    point_structs_all = [
        PointStruct(id=p["id"], vector=p["vector"], payload=p["payload"])
        for p in points
    ]
    for i in range(0, len(point_structs_all), max_batch):
        batch = point_structs_all[i : i + max_batch]
        attempt = 0
        while True:
            try:
                client.upsert(collection_name=collection, points=batch, wait=wait)
                break
            except Exception as _e:
                attempt += 1
                if attempt > retries:
                    raise
                _t.sleep(backoff * attempt)


# ----------------------------------------------------------------------------
# Message handling
# ----------------------------------------------------------------------------


def handle_message(
    cfg: ServiceConfig,
    processor: "EmbeddingProcessor",
    message: Any,
) -> None:
    import time
    from pathlib import Path as _Path
    from uuid import uuid5, NAMESPACE_DNS

    # Accept parsed dict or list (client passes parsed JSON already)
    if isinstance(message, list):
        # Process items sequentially
        for item in message:
            handle_message(cfg, processor, item)
        return

    if not isinstance(message, dict):
        raise ValueError("Invalid message type; expected object or array")

    platform = (message.get("platform") or "").strip()
    code = (message.get("code") or "").strip()
    job_id: Optional[str] = message.get("job_id")

    if not platform or not code:
        raise ValueError("platform and code are required in message")

    logging.info(f"Processing video: platform={platform}, code={code}")

    # Derive deterministic video_id (UUID) from platform/code
    video_id = str(uuid5(NAMESPACE_DNS, f"{platform}/{code}"))
    logging.info(f"Video UUID: {video_id}")

    # Build canonical S3 prefix and download from there
    prefix = build_frames_prefix(platform, code)
    downloader = S3FramesDownloader(
        bucket=cfg.s3_frames_bucket,
        region=cfg.aws_region,
        aws_access_key_id=cfg.aws_access_key,
        aws_secret_access_key=cfg.aws_secret_key,
        endpoint_url=cfg.s3_endpoint_url,
    )

    frames_with_sizes = downloader.list_frames_with_sizes(prefix)
    keys = [k for k, _ in frames_with_sizes]
    size_by_key = {k: sz for k, sz in frames_with_sizes}
    if not keys:
        logging.warning("No frames found under prefix %s", prefix)
        return

    logging.info(f"Found {len(keys)} frames to process")

    # Download frames locally
    local_paths: List[Path] = []
    for k in keys:
        local_path = cfg.frames_tmp_dir / k
        downloader.download(k, local_path)
        local_paths.append(local_path)

    # Compute embeddings (using pre-initialized processor)
    logging.info("Computing embeddings...")
    embeddings = compute_embeddings(
        frame_paths=local_paths,
        processor=processor,
    )

    if not embeddings:
        logging.warning("No embeddings generated for %s/%s", platform, code)
        return

    logging.info(f"Generated {len(embeddings)} embeddings")

    # Prepare Qdrant points with video_id reference
    points = prepare_qdrant_points(video_id, platform, code, job_id, embeddings)
    # Normalize payload path to S3 key (relative to frames_tmp_dir) and set created_at
    created_ts = int(time.time())
    for p in points:
        try:
            local_path = (
                _Path(p["payload"]["path"])
                if isinstance(p["payload"].get("path"), str)
                else None
            )
            if local_path:
                rel = str(local_path.relative_to(cfg.frames_tmp_dir))
                p["payload"]["path"] = rel
        except Exception:
            pass
        p["payload"]["created_at"] = created_ts

    # Upsert to Qdrant
    try:
        client = QdrantClient(
            url=cfg.qdrant_url,
            api_key=cfg.qdrant_api_key,
            prefer_grpc=cfg.qdrant_prefer_grpc,
            timeout=cfg.qdrant_timeout_seconds,
        )
        ensure_collection(client, cfg.qdrant_collection, cfg.embedding_dimension)

        # Aggregate video-level metadata (store directly in payload if needed; no local persist)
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

        # Build video payload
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

        # Upsert video embedding
        zero_vec = [0.0] * 512
        client.upsert(
            collection_name=cfg.watched_videos_collection,
            points=[PointStruct(id=video_id, vector=zero_vec, payload=video_payload)],
            wait=getattr(cfg, "qdrant_wait_upsert", True),
        )

        # Add aggregate stats to video payload (optional; remove if not needed in Qdrant)
        for p in points:
            p["payload"]["video_num_frames"] = num_frames
            p["payload"]["video_duration_seconds"] = duration_seconds
            p["payload"]["video_size_bytes"] = total_size_bytes

        # Upsert frame embeddings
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
            f"Failed to upsert to Qdrant: {e}."
        )

    # Cleanup downloaded frames
    for path in local_paths:
        try:
            path.unlink()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Service runner
# ----------------------------------------------------------------------------


def run_service() -> None:
    cfg = ServiceConfig.from_env()
    setup_logging(cfg.log_level)
    logging.info(
        "Qdrant URL configured: %s (api_key=%s)",
        cfg.qdrant_url,
        "set" if cfg.qdrant_api_key else "not set",
    )

    # Initialize embedding processor once
    logging.info(f"Initializing embedding processor with model: {cfg.vision_model_name}")
    embedding_config = EmbeddingConfig(
        vision_model_name=cfg.vision_model_name,
        orn_onnx_vision_model_name=cfg.orn_onnx_vision_model_name,
        orn_onnx_models_path=cfg.orn_onnx_models_path,
        orn_trt_models_path=cfg.orn_trt_models_path
    )
    processor = EmbeddingProcessor(embedding_config, cfg.hf_hub_offline)
    logging.info("Embedding processor initialized successfully")

    # Use shared RabbitMQ client
    mq_client = create_mq_client(
        host=cfg.mq_host,
        virtual_host=getattr(cfg, "mq_vhost", "/"),
        port=cfg.mq_port,
        username=cfg.mq_user,
        password=cfg.mq_pass,
        queue_name=cfg.rabbitmq_queue_name,
        dlq_exchange_name=cfg.rabbitmq_dlq_exchange_name,
        max_retries=int(os.getenv("MAX_RETRIES", "0")),
        retry_ttl_base=int(os.getenv("RETRY_BACKOFF_BASE", "60000")),
        retry_ttl_multiplier=float(os.getenv("RETRY_BACKOFF_MULTIPLIER", "2.0")),
        retry_ttl_max=int(os.getenv("RETRY_BACKOFF_MAX", "300000")),
        permanent_dlq_name=os.getenv(
            "PERMANENT_DLQ_NAME", f"{cfg.rabbitmq_queue_name}.permanent-dlq"
        ),
    )

    if not mq_client.connect():
        logging.critical("Failed to connect to RabbitMQ")
        sys.exit(1)

    processed = 0

    def _on_message(data: Any) -> None:
        nonlocal processed
        handle_message(cfg, processor, data)
        processed += 1
        if processed >= cfg.job_message_limit:
            raise KeyboardInterrupt("Message limit reached")

    logging.info(
        "Frames→Embeddings service started. Waiting for messages on '%s'...",
        cfg.rabbitmq_queue_name,
    )

    try:
        mq_client.consume_messages(
            callback=_on_message,
            idle_timeout_seconds=float(getattr(cfg, "idle_timeout_seconds", 5.0)),
            exit_on_idle=bool(getattr(cfg, "exit_on_idle", True)),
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
