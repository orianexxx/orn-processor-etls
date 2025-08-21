"""Embedding job core logic for Frames→Embeddings ETL.

This module downloads frames from S3, computes embeddings using the
shared image-to-embeddings processor, and prepares points for Qdrant.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from uuid import uuid5, NAMESPACE_DNS

# Import shared components
import sys

# Add shared modules to path  
_current_dir = Path(__file__).parent
_shared_dir = _current_dir.parent.parent.parent / "_shared"
_processor_src_dir = _shared_dir / "processors" / "image-to-embeddings" / "src"

# Insert processor path FIRST to ensure it takes precedence over any local conflicts
sys.path.insert(0, str(_processor_src_dir))
sys.path.insert(0, str(_shared_dir))

from clients.s3_client import S3Client

# Import processor classes directly (path precedence should handle conflicts)
from processor import ImageEmbeddingProcessor, EmbeddingResult

# Import the processor config using explicit path to avoid local config conflict
import importlib.util
_processor_config_path = _processor_src_dir / "config.py"
spec = importlib.util.spec_from_file_location("processor_config", _processor_config_path)
processor_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(processor_config)
ImageEmbeddingConfig = processor_config.ImageEmbeddingConfig

logger = logging.getLogger(__name__)


def build_frames_prefix(platform: str, code: str) -> str:
    """Canonical S3 prefix for frames: <platform>/<code>/"""
    return f"{platform}/{code}/"


def list_frame_keys_with_sizes(
    s3_client: S3Client, bucket: str, prefix: str
) -> List[Tuple[str, int]]:
    """List frame image files under S3 prefix with their sizes."""
    try:
        # Use boto3 client directly for listing since S3Client might not have this method
        s3_boto3 = s3_client.client
        items: List[Tuple[str, int]] = []
        continuation_token: Optional[str] = None

        while True:
            kwargs = {"Bucket": bucket, "Prefix": prefix}
            if continuation_token:
                kwargs["ContinuationToken"] = continuation_token

            resp = s3_boto3.list_objects_v2(**kwargs)

            for obj in resp.get("Contents", []) or []:
                key = obj["Key"]
                if key.lower().endswith((".jpg", ".jpeg", ".png")):
                    size = int(obj.get("Size", 0) or 0)
                    items.append((key, size))

            if resp.get("IsTruncated"):
                continuation_token = resp.get("NextContinuationToken")
            else:
                break

        return items
    except Exception as e:
        logger.error(f"Failed to list frames under prefix {prefix}: {e}")
        return []


def download_frames(
    s3_client: S3Client, bucket: str, frame_keys: List[str], local_dir: Path
) -> List[Path]:
    """Download frame files from S3 to local directory."""
    local_paths = []

    for key in frame_keys:
        local_path = local_dir / key
        local_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            s3_client.download_file(bucket, key, str(local_path))
            local_paths.append(local_path)
        except Exception as e:
            logger.warning(f"Failed to download {key}: {e}")
            continue

    return local_paths


def compute_embeddings(
    frame_paths: List[Path],
    model_name: str,
    model_device: str,
    model_batch_size: int,
    embedding_dim: int,
) -> List[EmbeddingResult]:
    """Compute embeddings for frame images using shared processor."""
    if not frame_paths:
        return []

    # Create config compatible with shared processor
    config = ImageEmbeddingConfig()
    config.model_name = model_name
    config.model_device = model_device
    config.model_batch_size = model_batch_size
    config.embedding_dimension = embedding_dim

    # Use shared processor
    processor = ImageEmbeddingProcessor(config)

    try:
        results = processor.encode_images(frame_paths)
        logger.info(
            f"Generated embeddings for {len([r for r in results if r.success])}/{len(results)} frames"
        )
        return results
    except Exception as e:
        logger.error(f"Failed to compute embeddings: {e}")
        return [
            EmbeddingResult(
                image_path=path, embedding=None, success=False, error=str(e)
            )
            for path in frame_paths
        ]


def prepare_qdrant_points(
    video_id: str,
    platform: str,
    code: str,
    job_id: Optional[str],
    embedding_results: List[EmbeddingResult],
) -> List[Dict[str, Any]]:
    """Prepare Qdrant points from embedding results."""
    points: List[Dict[str, Any]] = []

    for idx, result in enumerate(embedding_results):
        if not result.success or not result.embedding:
            logger.warning(
                f"Skipping failed embedding for {result.image_path}: {result.error}"
            )
            continue

        path = result.image_path
        embedding = result.embedding

        # Extract frame metadata from filename
        name = path.stem
        frame_number: Optional[int] = None
        frame_second: Optional[float] = None

        # Try to extract frame number (patterns: frame_000123, frame-123, or just numbers)
        m = re.search(r"frame[_-]?(\d+)", name)
        if m:
            try:
                frame_number = int(m.group(1))
            except ValueError:
                pass
        elif name.isdigit():
            try:
                frame_number = int(name)
            except ValueError:
                pass

        # Try to extract timestamp (any float number in filename)
        m2 = re.search(r"(\d+\.\d+)", name)
        if m2:
            try:
                frame_second = float(m2.group(1))
            except ValueError:
                pass

        # Generate deterministic UUID for frame
        fn = frame_number if frame_number is not None else idx
        fs = f"{frame_second:.2f}" if frame_second is not None else "na"
        point_id = str(uuid5(NAMESPACE_DNS, f"{platform}/{code}/{fn}/{fs}"))

        # Create point payload
        payload = {
            "id": point_id,
            "video_id": video_id,
            "platform": platform,
            "video_code": code,
            "path": str(path),
            "frame_number": frame_number if frame_number is not None else idx,
            "frame_second": (
                round(frame_second, 2) if frame_second is not None else None
            ),
            "created_at": None,  # Will be set by caller
        }

        if job_id:
            payload["job_id"] = job_id

        points.append({"id": point_id, "vector": embedding, "payload": payload})

    return points


def cleanup_local_frames(frame_paths: List[Path]) -> None:
    """Clean up downloaded frame files."""
    for path in frame_paths:
        try:
            if path.exists():
                path.unlink()
        except Exception as e:
            logger.warning(f"Failed to cleanup {path}: {e}")
