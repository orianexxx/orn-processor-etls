"""
Storage Service Module

This module provides storage operations using S3 for file storage
and Qdrant for vector/metadata storage, replacing SQL database operations.
"""

import json
import asyncio
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Tuple
from uuid import UUID, uuid4
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from qdrant_client.http.exceptions import UnexpectedResponse

from app.models.job import JobStatus
from app.utils.logging import get_logger

logger = get_logger(__name__)


class StorageService:
    """
    Storage service using S3 for file storage and Qdrant for metadata/vector storage.
    """

    def __init__(self,
                 s3_bucket: str,
                 qdrant_url: str,
                 qdrant_api_key: Optional[str] = None,
                 aws_access_key: Optional[str] = None,
                 aws_secret_key: Optional[str] = None,
                 aws_region: str = "us-east-1"):
        self.s3_bucket = s3_bucket

        # Use the enhanced Qdrant client manager with retry logic and SSL handling
        # Initialize as None first, will be created when needed (lazy initialization)
        self._qdrant_client = None
        self._qdrant_init_attempted = False

        self.logger = logger

        # Initialize S3 client
        if aws_access_key and aws_secret_key:
            self.s3_client = boto3.client(
                's3',
                aws_access_key_id=aws_access_key,
                aws_secret_access_key=aws_secret_key,
                region_name=aws_region
            )
        else:
            # Use default credentials from environment or IAM role
            self.s3_client = boto3.client('s3', region_name=aws_region)

        # Qdrant collection names
        self.jobs_collection = "jobs"
        self.items_collection = "items"

        # Flag to track initialization
        self._collections_initialized = False
    
    @property
    def qdrant_client(self):
        """Lazy initialization of Qdrant client."""
        if self._qdrant_client is None and not self._qdrant_init_attempted:
            self._qdrant_init_attempted = True
            try:
                from app.config.qdrant import get_qdrant_client_with_enhanced_retry
                self._qdrant_client = get_qdrant_client_with_enhanced_retry()
                if self._qdrant_client:
                    self.logger.info("Qdrant client initialized successfully")
                else:
                    self.logger.warning("Qdrant client initialization returned None")
            except Exception as e:
                self.logger.error(f"Failed to initialize Qdrant client: {e}")
                self._qdrant_client = None
        return self._qdrant_client

    async def _initialize_collections(self):
        """Initialize Qdrant collections if they don't exist."""
        try:
            # Create jobs collection
            try:
                self.qdrant_client.get_collection(self.jobs_collection)
            except UnexpectedResponse:
                self.qdrant_client.create_collection(
                    collection_name=self.jobs_collection,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE)  # Default embedding size
                )
                self.logger.info(f"Created Qdrant collection: {self.jobs_collection}")

            # Create items collection
            try:
                self.qdrant_client.get_collection(self.items_collection)
            except UnexpectedResponse:
                self.qdrant_client.create_collection(
                    collection_name=self.items_collection,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE)
                )
                self.logger.info(f"Created Qdrant collection: {self.items_collection}")

        except Exception as e:
            self.logger.error(f"Failed to initialize Qdrant collections: {e}")

    # Job-related methods
    async def create_job(self, source_uri: str, status: JobStatus = JobStatus.PENDING,
                        progress: int = 0, sdk_result: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Create a new job record."""
        job_id = str(uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()

        job_data = {
            "id": job_id,
            "source_uri": source_uri,
            "status": status.value,
            "progress": progress,
            "sdk_result": sdk_result,
            "created_at": timestamp,
            "updated_at": timestamp
        }

        try:
            # Store job metadata in Qdrant
            self.qdrant_client.upsert(
                collection_name=self.jobs_collection,
                points=[
                    PointStruct(
                        id=job_id,
                        vector=[0.0] * 384,  # Placeholder vector
                        payload=job_data
                    )
                ]
            )

            # Store job data in S3
            await self._store_job_in_s3(job_id, job_data)

            self.logger.info(f"Created job {job_id}")
            return job_data

        except Exception as e:
            self.logger.error(f"Failed to create job: {e}")
            raise

    async def get_job_by_id(self, job_id: UUID) -> Optional[dict[str, Any]]:
        """Retrieve a job by ID."""
        try:
            job_id_str = str(job_id)

            # Try to get from Qdrant first (faster)
            result = self.qdrant_client.retrieve(
                collection_name=self.jobs_collection,
                ids=[job_id_str]
            )

            if result:
                return result[0].payload

            # Fallback to S3
            return await self._get_job_from_s3(job_id_str)

        except Exception as e:
            self.logger.error(f"Failed to get job {job_id}: {e}")
            return None

    async def update_job(self, job_id: UUID, **updates) -> dict[str, Any]:
        """Update a job record."""
        try:
            job_id_str = str(job_id)

            # Get current job data
            current_job = await self.get_job_by_id(job_id)
            if not current_job:
                raise ValueError(f"Job {job_id} not found")

            # Update fields
            current_job.update(updates)
            current_job["updated_at"] = datetime.now(timezone.utc).isoformat()

            # Update in Qdrant
            self.qdrant_client.upsert(
                collection_name=self.jobs_collection,
                points=[
                    PointStruct(
                        id=job_id_str,
                        vector=[0.0] * 384,  # Placeholder vector
                        payload=current_job
                    )
                ]
            )

            # Update in S3
            await self._store_job_in_s3(job_id_str, current_job)

            self.logger.info(f"Updated job {job_id}")
            return current_job

        except Exception as e:
            self.logger.error(f"Failed to update job {job_id}: {e}")
            raise

    async def delete_job(self, job_id: UUID) -> bool:
        """Delete a job record."""
        try:
            job_id_str = str(job_id)

            # Delete from Qdrant
            self.qdrant_client.delete(
                collection_name=self.jobs_collection,
                points_selector=[job_id_str]
            )

            # Delete from S3
            await self._delete_job_from_s3(job_id_str)

            self.logger.info(f"Deleted job {job_id}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to delete job {job_id}: {e}")
            return False

    async def list_jobs(self, limit: int = 100, offset: int = 0,
                       status_filter: Optional[str] = None) -> tuple[list[dict[str, Any]], int]:
        """List jobs with optional filtering and pagination."""
        try:
            # Build filter
            filter_conditions = []
            if status_filter:
                filter_conditions.append(
                    FieldCondition(key="status", match=MatchValue(value=status_filter))
                )

            query_filter = Filter(must=filter_conditions) if filter_conditions else None

            # Search in Qdrant
            results = self.qdrant_client.scroll(
                collection_name=self.jobs_collection,
                scroll_filter=query_filter,
                limit=limit,
                offset=offset,
                with_payload=True
            )

            jobs = [point.payload for point in results[0]]

            # Get total count (approximate)
            collection_info = self.qdrant_client.get_collection(self.jobs_collection)
            total_count = collection_info.points_count

            return jobs, total_count

        except Exception as e:
            self.logger.error(f"Failed to list jobs: {e}")
            return [], 0

    async def count_jobs_by_status(self, status: JobStatus) -> int:
        """Count jobs by status."""
        try:
            results = self.qdrant_client.scroll(
                collection_name=self.jobs_collection,
                scroll_filter=Filter(
                    must=[FieldCondition(key="status", match=MatchValue(value=status.value))]
                ),
                limit=1,
                with_payload=False
            )

            # This is approximate - for exact counts, you'd need to scroll through all
            return len(results[0])

        except Exception as e:
            self.logger.error(f"Failed to count jobs by status {status}: {e}")
            return 0

    # S3 helper methods
    async def _store_job_in_s3(self, job_id: str, job_data: dict[str, Any]):
        """Store job data in S3."""
        try:
            key = f"jobs/{job_id}.json"
            self.s3_client.put_object(
                Bucket=self.s3_bucket,
                Key=key,
                Body=json.dumps(job_data, indent=2),
                ContentType='application/json'
            )
        except ClientError as e:
            self.logger.error(f"Failed to store job {job_id} in S3: {e}")
            raise

    async def _get_job_from_s3(self, job_id: str) -> Optional[dict[str, Any]]:
        """Retrieve job data from S3."""
        try:
            key = f"jobs/{job_id}.json"
            response = self.s3_client.get_object(Bucket=self.s3_bucket, Key=key)
            return json.loads(response['Body'].read().decode('utf-8'))
        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchKey':
                return None
            self.logger.error(f"Failed to get job {job_id} from S3: {e}")
            raise

    async def _delete_job_from_s3(self, job_id: str):
        """Delete job data from S3."""
        try:
            key = f"jobs/{job_id}.json"
            self.s3_client.delete_object(Bucket=self.s3_bucket, Key=key)
        except ClientError as e:
            self.logger.error(f"Failed to delete job {job_id} from S3: {e}")
            raise

    # File upload/download methods
    async def upload_file_to_s3(self, file_path: str, s3_key: str) -> str:
        """Upload a file to S3 and return the URL."""
        try:
            self.s3_client.upload_file(file_path, self.s3_bucket, s3_key)
            url = f"https://{self.s3_bucket}.s3.amazonaws.com/{s3_key}"
            self.logger.info(f"Uploaded file to S3: {url}")
            return url
        except ClientError as e:
            self.logger.error(f"Failed to upload file to S3: {e}")
            raise

    async def download_file_from_s3(self, s3_key: str, local_path: str):
        """Download a file from S3."""
        try:
            self.s3_client.download_file(self.s3_bucket, s3_key, local_path)
            self.logger.info(f"Downloaded file from S3: {s3_key} -> {local_path}")
        except ClientError as e:
            self.logger.error(f"Failed to download file from S3: {e}")
            raise

    async def store_vectors(self, job_id: str, vectors: list[list[float]], metadata: dict[str, Any]):
        """Store vectors in Qdrant with associated metadata."""
        try:
            points = [
                PointStruct(
                    id=f"{job_id}_{i}",
                    vector=vector,
                    payload={**metadata, "job_id": job_id, "vector_index": i}
                )
                for i, vector in enumerate(vectors)
            ]

            self.qdrant_client.upsert(
                collection_name="vectors",
                points=points
            )

            self.logger.info(f"Stored {len(vectors)} vectors for job {job_id}")

        except Exception as e:
            self.logger.error(f"Failed to store vectors for job {job_id}: {e}")
            raise

    async def search_similar_vectors(self, query_vector: list[float], limit: int = 10) -> list[dict[str, Any]]:
        """Search for similar vectors in Qdrant."""
        try:
            results = self.qdrant_client.search(
                collection_name="vectors",
                query_vector=query_vector,
                limit=limit,
                with_payload=True
            )

            return [
                {
                    "id": result.id,
                    "score": result.score,
                    "metadata": result.payload
                }
                for result in results
            ]

        except Exception as e:
            self.logger.error(f"Failed to search vectors: {e}")
            return []

    # Item-related methods
    async def create_item(self, name: str, description: str, price: int, **kwargs) -> dict[str, Any]:
        """Create a new item record."""
        item_id = str(uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()

        item_data = {
            "id": item_id,
            "name": name,
            "description": description,
            "price": price,
            "created_at": timestamp,
            "updated_at": timestamp,
            **kwargs
        }

        try:
            # Store item metadata in Qdrant
            self.qdrant_client.upsert(
                collection_name=self.items_collection,
                points=[
                    PointStruct(
                        id=item_id,
                        vector=[0.0] * 384,  # Placeholder vector
                        payload=item_data
                    )
                ]
            )

            # Store item data in S3
            await self._store_item_in_s3(item_id, item_data)

            self.logger.info(f"Created item {item_id}")
            return item_data

        except Exception as e:
            self.logger.error(f"Failed to create item: {e}")
            raise

    async def get_item(self, item_id: str) -> Optional[dict[str, Any]]:
        """Retrieve an item by ID."""
        try:
            # Try to get from Qdrant first (faster)
            result = self.qdrant_client.retrieve(
                collection_name=self.items_collection,
                ids=[item_id]
            )

            if result:
                return result[0].payload

            # Fallback to S3
            return await self._get_item_from_s3(item_id)

        except Exception as e:
            self.logger.error(f"Failed to get item {item_id}: {e}")
            return None

    async def update_item(self, item_id: str, **updates) -> bool:
        """Update an item record."""
        try:
            # Get current item data
            current_item = await self.get_item(item_id)
            if not current_item:
                return False

            # Update fields
            current_item.update(updates)
            current_item["updated_at"] = datetime.now(timezone.utc).isoformat()

            # Update in Qdrant
            self.qdrant_client.upsert(
                collection_name=self.items_collection,
                points=[
                    PointStruct(
                        id=item_id,
                        vector=[0.0] * 384,  # Placeholder vector
                        payload=current_item
                    )
                ]
            )

            # Update in S3
            await self._store_item_in_s3(item_id, current_item)

            self.logger.info(f"Updated item {item_id}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to update item {item_id}: {e}")
            return False

    async def delete_item(self, item_id: str) -> bool:
        """Delete an item record."""
        try:
            # Delete from Qdrant
            self.qdrant_client.delete(
                collection_name=self.items_collection,
                points_selector=[item_id]
            )

            # Delete from S3
            await self._delete_item_from_s3(item_id)

            self.logger.info(f"Deleted item {item_id}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to delete item {item_id}: {e}")
            return False

    async def list_items(self, limit: int = 100, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """List items with pagination."""
        try:
            # Search in Qdrant
            results = self.qdrant_client.scroll(
                collection_name=self.items_collection,
                limit=limit,
                offset=offset,
                with_payload=True
            )

            items = [point.payload for point in results[0]]

            # Get total count (approximate)
            collection_info = self.qdrant_client.get_collection(self.items_collection)
            total_count = collection_info.points_count

            return items, total_count

        except Exception as e:
            self.logger.error(f"Failed to list items: {e}")
            return [], 0

    # S3 helper methods for items
    async def _store_item_in_s3(self, item_id: str, item_data: dict[str, Any]):
        """Store item data in S3."""
        try:
            key = f"items/{item_id}.json"
            self.s3_client.put_object(
                Bucket=self.s3_bucket,
                Key=key,
                Body=json.dumps(item_data, indent=2),
                ContentType='application/json'
            )
        except ClientError as e:
            self.logger.error(f"Failed to store item {item_id} in S3: {e}")
            raise

    async def _get_item_from_s3(self, item_id: str) -> Optional[dict[str, Any]]:
        """Retrieve item data from S3."""
        try:
            key = f"items/{item_id}.json"
            response = self.s3_client.get_object(Bucket=self.s3_bucket, Key=key)
            return json.loads(response['Body'].read().decode('utf-8'))
        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchKey':
                return None
            self.logger.error(f"Failed to get item {item_id} from S3: {e}")
            raise

    async def _delete_item_from_s3(self, item_id: str):
        """Delete item data from S3."""
        try:
            key = f"items/{item_id}.json"
            self.s3_client.delete_object(Bucket=self.s3_bucket, Key=key)
        except ClientError as e:
            self.logger.error(f"Failed to delete item {item_id} from S3: {e}")
            raise


# Global storage service instance
_storage_service: Optional[StorageService] = None


def get_storage_service() -> StorageService:
    """Get the global storage service instance."""
    global _storage_service

    if _storage_service is None:
        from app.config import settings
        _storage_service = StorageService(
            s3_bucket=settings.S3_BUCKET,
            qdrant_url=settings.QDRANT_URL,
            qdrant_api_key=settings.QDRANT_API_KEY,
            aws_access_key=settings.AWS_ACCESS_KEY_ID,
            aws_secret_key=settings.AWS_SECRET_ACCESS_KEY,
            aws_region=settings.AWS_REGION
        )

    return _storage_service
