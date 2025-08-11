"""Frames → Embeddings ETL service entry point.

Consumes RabbitMQ messages, downloads frames from S3, computes embeddings on
CPU using the shared embedding processor, and upserts them into Qdrant.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, List

import pika
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from qdrant_client.http.exceptions import UnexpectedResponse

# ----------------------------------------------------------------------------
# Load config from dedicated module (like ETL 01)
from config.config import ServiceConfig

# ----------------------------------------------------------------------------
# Core imports (local only, no .context dependencies)
from src.core.embedding_job import (
    S3FramesDownloader,
    build_frames_prefix,
    compute_embeddings,
    prepare_qdrant_points,
)
from src.core.json_storage import JsonStorage
from src.services.health_server import HealthServer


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


def upsert_points(client: QdrantClient, collection: str, points: List[Dict[str, Any]]) -> None:
    point_structs = [
        PointStruct(id=p["id"], vector=p["vector"], payload=p["payload"]) for p in points
    ]
    client.upsert(collection_name=collection, points=point_structs)


# ----------------------------------------------------------------------------
# Message handling
# ----------------------------------------------------------------------------

def handle_message(cfg: ServiceConfig, storage: JsonStorage, body: bytes) -> None:
    data = json.loads(body.decode("utf-8"))
    platform = (data.get("platform") or "").strip()
    code = (data.get("code") or "").strip()
    job_id: Optional[str] = data.get("job_id")
    frames_prefix = data.get("frames_prefix")

    if not platform or not code:
        raise ValueError("platform and code are required in message")

    logging.info(f"Processing video: platform={platform}, code={code}")
    
    # Create or update video entry and get deterministic UUID
    video_id = storage.add_video(platform, code, {"job_id": job_id} if job_id else None)
    logging.info(f"Video UUID: {video_id}")

    # Build S3 prefix and download
    prefix = build_frames_prefix(platform, code, frames_prefix, cfg.s3_frames_subdir)
    downloader = S3FramesDownloader(
        bucket=cfg.s3_frames_bucket,
        region=cfg.aws_region,
        aws_access_key_id=cfg.aws_access_key,
        aws_secret_access_key=cfg.aws_secret_key,
    )

    keys = downloader.list_frames(prefix)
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

    # Compute embeddings (CPU or GPU based on config)
    logging.info(f"Computing embeddings on {cfg.model_device}...")
    embeddings = compute_embeddings(
        frame_paths=local_paths,
        model_name=cfg.model_name,
        model_device=cfg.model_device,
        model_batch_size=cfg.model_batch_size,
        embedding_dim=cfg.embedding_dimension,
    )

    if not embeddings:
        logging.warning("No embeddings generated for %s/%s", platform, code)
        return

    logging.info(f"Generated {len(embeddings)} embeddings")

    # Prepare Qdrant points with video_id reference
    points = prepare_qdrant_points(video_id, platform, code, job_id, embeddings)
    
    # Store frame metadata in JSON
    storage.add_frames(video_id, platform, code, points)
    logging.info(f"Stored {len(points)} frame entries in JSON storage")
    
    # Upsert to Qdrant
    try:
        client = QdrantClient(url=cfg.qdrant_url, api_key=cfg.qdrant_api_key)
        ensure_collection(client, cfg.qdrant_collection, cfg.embedding_dimension)
        upsert_points(client, cfg.qdrant_collection, points)
        logging.info(f"Upserted {len(points)} frame embeddings to Qdrant for {platform}/{code}")
    except Exception as e:
        logging.error(f"Failed to upsert to Qdrant: {e}. Frame data still saved locally.")
    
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
    
    # Initialize JSON storage
    storage = JsonStorage(Path("./qdrant"))
    logging.info(f"Initialized JSON storage at ./qdrant")
    
    # Log device info
    import torch
    if cfg.model_device == "auto":
        if torch.cuda.is_available():
            logging.info(f"GPU available: {torch.cuda.get_device_name(0)}")
        else:
            logging.info("Running on CPU (no GPU available)")
    else:
        logging.info(f"Device configured: {cfg.model_device}")

    # Start health server
    health = HealthServer(port=cfg.health_check_port)
    health.start()

    credentials = pika.PlainCredentials(cfg.mq_user, cfg.mq_pass)
    params = pika.ConnectionParameters(host=cfg.mq_host, port=cfg.mq_port, credentials=credentials)
    connection = pika.BlockingConnection(params)
    channel = connection.channel()
    channel.queue_declare(queue=cfg.mq_queue, durable=True)

    processed = 0

    def _callback(ch, method, properties, body):
        nonlocal processed
        try:
            handle_message(cfg, storage, body)
            ch.basic_ack(delivery_tag=method.delivery_tag)
        except Exception as e:
            logging.exception("Failed to process message: %s", e)
            # Nack with requeue=false to avoid tight loops; DLQ should be set at broker policy level
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        finally:
            processed += 1
            if processed >= cfg.job_message_limit:
                # Graceful shutdown
                ch.stop_consuming()

    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=cfg.mq_queue, on_message_callback=_callback)

    logging.info("Frames→Embeddings service started. Waiting for messages on '%s'...", cfg.mq_queue)
    try:
        channel.start_consuming()
    finally:
        try:
            connection.close()
        except Exception:
            pass


if __name__ == "__main__":
    # Use python3
    run_service()
