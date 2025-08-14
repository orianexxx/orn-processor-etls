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

from config.config import ServiceConfig

# Ensure shared utils may be importable if ever needed (keep consistent path)
_service_dir = Path(__file__).parent
_etls_root = _service_dir.parent
_repo_root = _etls_root.parent
import sys as _sys
_candidate_utils = [
	_etls_root / "utils" / "py",
	_repo_root / "etls" / "utils" / "py",
	_repo_root / "utils" / "py",
]
for _p in _candidate_utils:
	if _p.exists():
		_sys.path.insert(0, str(_p))
		break

from src.embedding_job import (
    S3FramesDownloader,
    build_frames_prefix,
    compute_embeddings,
    prepare_qdrant_points,
)
from src.json_storage import JsonStorage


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
    point_structs_all = [PointStruct(id=p["id"], vector=p["vector"], payload=p["payload"]) for p in points]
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

def handle_message(cfg: ServiceConfig, storage: JsonStorage, body: bytes) -> None:
    import time
    from pathlib import Path as _Path
    data = json.loads(body.decode("utf-8"))
    platform = (data.get("platform") or "").strip()
    code = (data.get("code") or "").strip()
    job_id: Optional[str] = data.get("job_id")
    frames_prefix = None

    if not platform or not code:
        raise ValueError("platform and code are required in message")

    logging.info(f"Processing video: platform={platform}, code={code}")
    
    # Create or update video entry and get deterministic UUID
    video_id = storage.add_video(platform, code, {"job_id": job_id} if job_id else None)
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
    # Normalize payload path to S3 key (relative to frames_tmp_dir) and set created_at
    created_ts = int(time.time())
    for p in points:
        try:
            local_path = _Path(p["payload"]["path"]) if isinstance(p["payload"].get("path"), str) else None
            if local_path:
                rel = str(local_path.relative_to(cfg.frames_tmp_dir))
                p["payload"]["path"] = rel
        except Exception:
            pass
        p["payload"]["created_at"] = created_ts
    
    # Store frame metadata in JSON
    storage.add_frames(video_id, platform, code, points)
    logging.info(f"Stored {len(points)} frame entries in JSON storage")
    
    # Upsert to Qdrant (also ensure watched_videos metadata exists)
    try:
        client = QdrantClient(
            url=cfg.qdrant_url,
            api_key=cfg.qdrant_api_key,
            prefer_grpc=cfg.qdrant_prefer_grpc,
            timeout=cfg.qdrant_timeout_seconds,
        )
        ensure_collection(client, cfg.qdrant_collection, cfg.embedding_dimension)
        ensure_collection(client, cfg.watched_videos_collection, 512)

        # Aggregate video-level metadata
        num_frames = len(points)
        duration_seconds: Optional[float] = None
        try:
            secs = [p["payload"].get("frame_second") for p in points if p["payload"].get("frame_second") is not None]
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

        # Persist aggregate stats in local JSON too
        storage.update_video_stats(
            video_id,
            number_of_frames=num_frames,
            duration_seconds=duration_seconds,
            size_bytes=total_size_bytes,
        )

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

        zero_vec = [0.0] * 512
        client.upsert(
            collection_name=cfg.watched_videos_collection,
            points=[PointStruct(id=video_id, vector=zero_vec, payload=video_payload)],
            wait=getattr(cfg, "qdrant_wait_upsert", True),
        )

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
    logging.info("Qdrant URL configured: %s (api_key=%s)", cfg.qdrant_url, "set" if cfg.qdrant_api_key else "not set")
    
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

    credentials = pika.PlainCredentials(cfg.mq_user, cfg.mq_pass)
    params = pika.ConnectionParameters(
        host=cfg.mq_host,
        port=cfg.mq_port,
        virtual_host=getattr(cfg, "mq_vhost", "/"),
        credentials=credentials,
    )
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

    logging.info("Frames→Embeddings service started. Waiting for messages on '%s'...", cfg.mq_queue)

    # Implement idle-exit consumption loop
    try:
        while True:
            method, properties, body = channel.basic_get(queue=cfg.mq_queue, auto_ack=False)
            if method is None:
                if cfg.exit_on_idle:
                    logging.info("No more messages in queue. Exiting due to idle.")
                    break
                else:
                    # Sleep briefly then continue polling
                    import time as _t
                    _t.sleep(max(0.1, float(cfg.idle_timeout_seconds)))
                    continue
            try:
                _callback(channel, method, properties, body)
            except Exception:
                # _callback handles its own acks/nacks and exceptions
                pass
            if processed >= cfg.job_message_limit:
                logging.info("Processed job_message_limit=%d. Exiting.", cfg.job_message_limit)
                break
    finally:
        try:
            connection.close()
        except Exception:
            pass


if __name__ == "__main__":
    # Use python3
    run_service()
