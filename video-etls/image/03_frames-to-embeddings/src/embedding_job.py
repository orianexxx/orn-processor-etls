"""Embedding job core logic for Frames→Embeddings ETL.

This module downloads frames from S3, computes embeddings using the
existing SDK embedding processor, and prepares points for Qdrant.
"""
from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from .embedding_processor import EmbeddingProcessor, EmbeddingConfig

logger = logging.getLogger(__name__)


class S3FramesDownloader:
    def __init__(
        self,
        bucket: str,
        region: str,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
    ) -> None:
        if aws_access_key_id and aws_secret_access_key:
            self.s3 = boto3.client(
                "s3",
                region_name=region,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
            )
        else:
            self.s3 = boto3.client("s3", region_name=region)
        self.bucket = bucket

    def list_frames(self, prefix: str) -> List[str]:
        keys: List[str] = []
        continuation_token: Optional[str] = None
        while True:
            kwargs = {"Bucket": self.bucket, "Prefix": prefix}
            if continuation_token:
                kwargs["ContinuationToken"] = continuation_token
            resp = self.s3.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []) or []:
                key = obj["Key"]
                if key.lower().endswith((".jpg", ".jpeg", ".png")):
                    keys.append(key)
            if resp.get("IsTruncated"):
                continuation_token = resp.get("NextContinuationToken")
            else:
                break
        return keys

    def list_frames_with_sizes(self, prefix: str) -> List[tuple[str, int]]:
        items: List[tuple[str, int]] = []
        continuation_token: Optional[str] = None
        while True:
            kwargs = {"Bucket": self.bucket, "Prefix": prefix}
            if continuation_token:
                kwargs["ContinuationToken"] = continuation_token
            resp = self.s3.list_objects_v2(**kwargs)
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

    def download(self, key: str, local_path: Path) -> None:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self.s3.download_file(self.bucket, key, str(local_path))


def build_frames_prefix(platform: str, code: str, frames_prefix: str | None, default_subdir: str) -> str:
    if frames_prefix:
        return frames_prefix.strip("/") + "/"
    # Default: <platform>/<code>/
    # ETL 02 uploads to s3://oriane-frames/<platform>/<code>/<frame>_<sec>.png
    # Keep compatibility if default_subdir provided (non-empty)
    default_subdir = default_subdir.strip("/")
    if default_subdir:
        return f"{platform}/{code}/{default_subdir}/"
    return f"{platform}/{code}/"


def compute_embeddings(
    frame_paths: List[Path],
    model_name: str,
    model_device: str,
    model_batch_size: int,
    embedding_dim: int,
) -> List[Tuple[Path, List[float]]]:
    # Minimal duck-typed config expected by EmbeddingProcessor
    cfg = EmbeddingConfig(
        model_name=model_name,
        model_device=model_device,
        model_batch_size=model_batch_size,
        embedding_dim=embedding_dim,
    )
    processor = EmbeddingProcessor(cfg)
    vectors = processor.encode_frames(frame_paths)
    # Pair paths with vectors
    paired: List[Tuple[Path, List[float]]] = []
    for p, v in zip(frame_paths, vectors):
        if v is not None:
            paired.append((p, v))
    return paired


def prepare_qdrant_points(
    video_id: str,
    platform: str,
    code: str,
    job_id: Optional[str],
    embeddings: List[Tuple[Path, List[float]]],
) -> List[Dict[str, Any]]:
    """Prepare Qdrant points with video_id reference."""
    from uuid import uuid5, NAMESPACE_DNS
    points: List[Dict[str, Any]] = []
    for idx, (path, vector) in enumerate(embeddings):
        # Derive frame number/second from filename if present (best-effort)
        name = path.stem
        frame_number: Optional[int] = None
        frame_second: Optional[float] = None
        # Common patterns: frame_000123, second_12.34_frame_001, or just numbers
        import re
        
        # Try to extract frame number
        m = re.search(r"frame[_-]?(\d+)", name)
        if m:
            try:
                frame_number = int(m.group(1))
            except ValueError:
                frame_number = None
        elif name.isdigit():
            frame_number = int(name)
        
        # Try to extract timestamp
        m2 = re.search(r"(\d+\.\d+)", name)  # Any float number in filename
        if m2:
            try:
                frame_second = float(m2.group(1))
            except ValueError:
                frame_second = None

        # Deterministic UUID for frame based on platform/code/frame_number/frame_second
        # Ensures stable IDs across re-processing
        fn = frame_number if frame_number is not None else idx
        fs = f"{frame_second:.2f}" if frame_second is not None else "na"
        point_id = str(uuid5(NAMESPACE_DNS, f"{platform}/{code}/{fn}/{fs}"))
        
        payload = {
            "id": point_id,
            "video_id": video_id,  # Reference to parent video
            "platform": platform,
            "video_code": code,
            "path": str(path),
            "frame_number": frame_number if frame_number is not None else idx,
            "frame_second": round(frame_second, 2) if frame_second is not None else None,
            "created_at": None,  # Will be set by storage
        }
        if job_id:
            payload["job_id"] = job_id
        
        points.append({"id": point_id, "vector": vector, "payload": payload})
    return points
