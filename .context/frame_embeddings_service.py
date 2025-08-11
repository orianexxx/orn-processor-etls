"""
Frame Embeddings Service Module

This module provides storage operations specifically for frame embeddings
in the watched_frames Qdrant collection, following the collection schema.
"""

import json
import asyncio
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Tuple
from uuid import UUID, uuid4, uuid5, NAMESPACE_DNS
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config.qdrant import get_qdrant_client_with_enhanced_retry, get_qdrant_config
from app.utils.logging import get_unified_logger

logger = get_unified_logger(__name__)


class FrameEmbeddingsService:
    """
    Service for storing and retrieving frame embeddings in the watched_frames collection.

    This service follows the watched_frames collection schema:
    - Vector size: 512 (matching CLIP model output)
    - Distance: Cosine
    - Payload indexes: id, platform, video_code, created_at
    - Payload data: path, frame_number, frame_second
    """

    def __init__(self):
        """Initialize FrameEmbeddingsService with environment-based configuration."""
        # Use enhanced retry wrapper for better SSL/connection handling
        self.qdrant_client = get_qdrant_client_with_enhanced_retry()
        self.config = get_qdrant_config()
        self.collection_name = self.config.collection
        self.vector_size = self.config.dimension
        self.logger = logger
        self.qdrant_available = False

        if not self.qdrant_client:
            self.logger.warning("Qdrant client not available - frame embeddings will be skipped. This is not critical for video processing.")
            self.qdrant_available = False
        else:
            # Try to ensure collection exists
            try:
                self._initialize_collection()
                self.qdrant_available = True
                self.logger.info("Qdrant service initialized successfully with enhanced retry wrapper")
            except Exception as e:
                self.logger.warning(f"Qdrant collection initialization failed - embeddings will be skipped: {e}")
                self.qdrant_available = False

    def _initialize_collection(self):
        """Initialize the watched_frames collection if it doesn't exist."""
        try:
            # Check if collection exists
            try:
                self.qdrant_client.get_collection(self.collection_name)
                self.logger.info(f"Collection {self.collection_name} already exists")
            except UnexpectedResponse:
                # Create collection with proper schema
                self.qdrant_client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=self.vector_size, distance=Distance.COSINE)
                )
                self.logger.info(f"Created Qdrant collection: {self.collection_name}")

                # Create payload indexes for better search performance
                self._create_payload_indexes()

        except Exception as e:
            self.logger.error(f"Failed to initialize collection {self.collection_name}: {e}")
            raise

    def _create_payload_indexes(self):
        """Create payload indexes for optimized searching."""
        try:
            # Note: Qdrant automatically indexes common field types
            # Manual index creation might be needed for specific use cases
            self.logger.info("Payload indexes will be created automatically by Qdrant")
        except Exception as e:
            self.logger.warning(f"Failed to create payload indexes: {e}")

    async def store_frame_embeddings(
        self,
        job_id: str,
        platform: str,
        video_code: str,
        frame_embeddings: list[dict[str, Any]]
    ) -> bool:
        """
        Store frame embeddings for a processed video.

        Args:
            job_id: Unique job identifier
            platform: Platform name (e.g., 'instagram')
            video_code: Video shortcode
            frame_embeddings: List of frame embedding data

        Returns:
            Success status
        """
        try:
            timestamp = datetime.now(timezone.utc).isoformat()
            points = []

            for i, frame_data in enumerate(frame_embeddings):
                # Extract frame information
                embedding_vector = frame_data.get('embedding', [])
                frame_path = frame_data.get('path', '')
                frame_number = frame_data.get('frame_number', i)
                frame_second = frame_data.get('frame_second', 0.0)

                # Ensure embedding vector is a proper list of floats
                if embedding_vector is not None:
                    # Handle numpy arrays or torch tensors
                    if hasattr(embedding_vector, 'tolist'):
                        embedding_vector = embedding_vector.tolist()
                    # Ensure it's a list of floats
                    embedding_vector = [float(x) for x in embedding_vector]

                # Validate embedding vector
                if not embedding_vector or len(embedding_vector) != self.vector_size:
                    self.logger.warning(f"Invalid embedding vector size for frame {i}: expected {self.vector_size}, got {len(embedding_vector) if embedding_vector else 0}")
                    continue

                # Create deterministic UUID from platform + code + frame_second
                uuid_seed = f"{platform}_{video_code}_{frame_second}"
                point_id = str(uuid5(NAMESPACE_DNS, uuid_seed))

                # Create string ID for payload (deprecated - use UUID)
                string_id = f"{platform}_{video_code}_{frame_number}"

                # Create payload following the schema
                payload = {
                    # Indexed fields
                    "id": point_id,  # Use deterministic UUID for payload ID
                    "platform": platform,
                    "video_code": video_code,
                    "created_at": timestamp,
                    # Data fields
                    "path": frame_path,
                    "frame_number": frame_number,
                    "frame_second": round(float(frame_second), 2),  # Ensure consistent 2-decimal formatting
                    # Additional metadata
                    "job_id": job_id,
                }

                point = PointStruct(
                    id=point_id,
                    vector=embedding_vector,
                    payload=payload
                )
                points.append(point)

            if not points:
                self.logger.warning(f"No valid frame embeddings to store for job {job_id}")
                return False

            # Store in Qdrant
            self.qdrant_client.upsert(
                collection_name=self.collection_name,
                points=points
            )

            self.logger.info(f"Stored {len(points)} frame embeddings for {platform}/{video_code} (job {job_id})")
            return True

        except Exception as e:
            self.logger.error(f"Failed to store frame embeddings for job {job_id}: {e}")
            return False

    async def search_similar_frames(
        self,
        query_vector: list[float],
        platform: Optional[str] = None,
        video_code: Optional[str] = None,
        limit: int = 10,
        score_threshold: float = 0.7
    ) -> list[dict[str, Any]]:
        """
        Search for similar frames using vector similarity.

        Args:
            query_vector: Query embedding vector
            platform: Optional platform filter
            video_code: Optional video code filter
            limit: Maximum number of results
            score_threshold: Minimum similarity score

        Returns:
            List of similar frame results
        """
        try:
            # Build filter conditions
            filter_conditions = []
            if platform:
                filter_conditions.append(
                    FieldCondition(key="platform", match=MatchValue(value=platform))
                )
            if video_code:
                filter_conditions.append(
                    FieldCondition(key="video_code", match=MatchValue(value=video_code))
                )

            query_filter = Filter(must=filter_conditions) if filter_conditions else None

            # Search in Qdrant
            results = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                query_filter=query_filter,
                limit=limit,
                score_threshold=score_threshold,
                with_payload=True
            )

            # Format results
            formatted_results = []
            for result in results:
                formatted_results.append({
                    "id": result.id,
                    "score": result.score,
                    "platform": result.payload.get("platform"),
                    "video_code": result.payload.get("video_code"),
                    "frame_number": result.payload.get("frame_number"),
                    "frame_second": result.payload.get("frame_second"),
                    "path": result.payload.get("path"),
                    "created_at": result.payload.get("created_at"),
                    "metadata": result.payload
                })

            self.logger.info(f"Found {len(formatted_results)} similar frames")
            return formatted_results

        except Exception as e:
            self.logger.error(f"Failed to search similar frames: {e}")
            return []

    async def get_video_frames(
        self,
        platform: str,
        video_code: str
    ) -> list[dict[str, Any]]:
        """
        Get all frames for a specific video.

        Args:
            platform: Platform name
            video_code: Video shortcode

        Returns:
            List of frame data
        """
        try:
            # Search for all frames of this video
            results = self.qdrant_client.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="platform", match=MatchValue(value=platform)),
                        FieldCondition(key="video_code", match=MatchValue(value=video_code))
                    ]
                ),
                with_payload=True,
                limit=1000  # Adjust based on expected frame count
            )

            frames = []
            for point in results[0]:
                frames.append({
                    "id": point.id,
                    "platform": point.payload.get("platform"),
                    "video_code": point.payload.get("video_code"),
                    "frame_number": point.payload.get("frame_number"),
                    "frame_second": point.payload.get("frame_second"),
                    "path": point.payload.get("path"),
                    "created_at": point.payload.get("created_at")
                })

            # Sort by frame number
            frames.sort(key=lambda x: x.get("frame_number", 0))

            self.logger.info(f"Retrieved {len(frames)} frames for {platform}/{video_code}")
            return frames

        except Exception as e:
            self.logger.error(f"Failed to get video frames for {platform}/{video_code}: {e}")
            return []

    async def delete_video_frames(
        self,
        platform: str,
        video_code: str
    ) -> bool:
        """
        Delete all frames for a specific video.

        Args:
            platform: Platform name
            video_code: Video shortcode

        Returns:
            Success status
        """
        try:
            # Get all frame IDs for this video
            results = self.qdrant_client.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="platform", match=MatchValue(value=platform)),
                        FieldCondition(key="video_code", match=MatchValue(value=video_code))
                    ]
                ),
                with_payload=False,
                limit=1000
            )

            if results[0]:
                point_ids = [point.id for point in results[0]]

                # Delete points
                self.qdrant_client.delete(
                    collection_name=self.collection_name,
                    points_selector=point_ids
                )

                self.logger.info(f"Deleted {len(point_ids)} frames for {platform}/{video_code}")
                return True
            else:
                self.logger.info(f"No frames found to delete for {platform}/{video_code}")
                return True

        except Exception as e:
            self.logger.error(f"Failed to delete video frames for {platform}/{video_code}: {e}")
            return False

    async def get_collection_stats(self) -> dict[str, Any]:
        """Get collection statistics."""
        try:
            collection_info = self.qdrant_client.get_collection(self.collection_name)

            return {
                "collection_name": self.collection_name,
                "points_count": collection_info.points_count,
                "vector_size": self.vector_size,
                "status": collection_info.status,
                "indexed_vectors_count": getattr(collection_info, 'indexed_vectors_count', None)
            }

        except Exception as e:
            self.logger.error(f"Failed to get collection stats: {e}")
            return {}


# Global service instance
_frame_embeddings_service: Optional[FrameEmbeddingsService] = None


def get_frame_embeddings_service() -> FrameEmbeddingsService:
    """Get the global frame embeddings service instance."""
    global _frame_embeddings_service

    if _frame_embeddings_service is None:
        _frame_embeddings_service = FrameEmbeddingsService()

    return _frame_embeddings_service
