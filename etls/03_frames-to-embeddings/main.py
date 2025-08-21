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
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from qdrant_client.http.exceptions import UnexpectedResponse

from config.config import ServiceConfig
from clients.rabbitmq_client import create_client as create_mq_client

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
from src.embedding_processor import EmbeddingProcessor, EmbeddingConfig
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
    storage: JsonStorage,
    processor: "EmbeddingProcessor",
    message: Any,
) -> None:
    import time
    from pathlib import Path as _Path

    # Accept parsed dict or list (client passes parsed JSON already)
    if isinstance(message, list):
        # Process items sequentially
        for item in message:
            handle_message(cfg, storage, processor, item)
        return

    if not isinstance(message, dict):
        raise ValueError("Invalid message type; expected object or array")

    platform = (message.get("platform") or "").strip()
    code = (message.get("code") or "").strip()
    job_id: Optional[str] = message.get("job_id")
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

    # Compute embeddings (using pre-initialized processor)
    logging.info(f"Computing embeddings on {cfg.model_device}...")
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
        logging.info(
            f"Upserted {len(points)} frame embeddings to Qdrant for {platform}/{code}"
        )
    except Exception as e:
        logging.error(
            f"Failed to upsert to Qdrant: {e}. Frame data still saved locally."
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

    # Initialize embedding processor once (avoids re-downloading model for each message)
    logging.info(f"Initializing embedding processor with model: {cfg.model_name}")
    embedding_config = EmbeddingConfig(
        model_name=cfg.model_name,
        model_device=cfg.model_device,
        model_batch_size=cfg.model_batch_size,
        embedding_dim=cfg.embedding_dimension,
    )
    processor = EmbeddingProcessor(embedding_config, cfg.hf_hub_offline)
    logging.info("Embedding processor initialized successfully")

    # Use shared RabbitMQ client (no queue declares; infra must provision queues)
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
        handle_message(cfg, storage, processor, data)
        processed += 1
        if processed >= cfg.job_message_limit:
            # Signal to stop via KeyboardInterrupt; client will re-raise for us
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
    # Use python3
    run_service()
