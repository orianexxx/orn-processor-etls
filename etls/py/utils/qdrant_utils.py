"""qdrant_utils.py – Shared Qdrant helpers for ETL services."""

from __future__ import annotations

from typing import Any, Dict, List

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from qdrant_client.http.exceptions import UnexpectedResponse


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
            except Exception:
                attempt += 1
                if attempt > retries:
                    raise
                _t.sleep(backoff * attempt)


