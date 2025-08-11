"""
Job Service Module

This module defines the service layer for job management.
It orchestrates between the job repository and SDK adapter
and provides high-level operations with error handling, retries, and proper mapping.
"""

import asyncio
from typing import List, Optional, Dict, Any, Tuple
from uuid import UUID
from pathlib import Path

from fastapi import HTTPException
from oriane_extraction_sdk.exceptions import OrianeExtractionError

from app.services.storage_service import get_storage_service
from app.services.frame_embeddings_service import get_frame_embeddings_service
from app.models.job import JobStatus
from app.services.sdk_adapter import get_sdk, map_processing_result_to_dict
from app.utils.logging import get_logger

logger = get_logger(__name__)


class JobService:
    """
    Service class for job management.

    Orchestrates repository and SDK adapter operations with proper error handling,
    retries, and status mapping.
    """

    def __init__(self, max_retries: int = 3, retry_delay: float = 1.0):
        self.storage = get_storage_service()
        self.logger = logger
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    async def _retry_operation(self, operation, *args, **kwargs):
        """
        Retry an operation with exponential backoff.
        """
        last_exception = None

        for attempt in range(self.max_retries):
            try:
                return await operation(*args, **kwargs)
            except Exception as e:
                last_exception = e
                if attempt < self.max_retries - 1:
                    delay = self.retry_delay * (2 ** attempt)
                    self.logger.warning(
                        f"Operation failed (attempt {attempt + 1}/{self.max_retries}), "
                        f"retrying in {delay}s: {str(e)}"
                    )
                    await asyncio.sleep(delay)
                else:
                    self.logger.error(
                        f"Operation failed after {self.max_retries} attempts: {str(e)}"
                    )

        raise last_exception

    async def _store_frame_embeddings(self, job_id: str, source_uri: str, processing_result) -> bool:
        """
        Store frame embeddings in the watched_frames Qdrant collection.

        Args:
            job_id: Job identifier
            source_uri: Source video URI (e.g., s3://oriane-contents/instagram/shortcode/video.mp4)
            processing_result: SDK processing result containing frame embeddings

        Returns:
            Success status
        """
        try:
            # Parse source URI to extract platform and video code
            platform, video_code = self._parse_source_uri(source_uri)
            if not platform or not video_code:
                self.logger.warning(f"Could not parse platform/video_code from source_uri: {source_uri}")
                return False

            # Check if we have embeddings to store
            if not hasattr(processing_result, 'embeddings') or not processing_result.embeddings:
                self.logger.info(f"No embeddings to store for job {job_id}")
                return True

            # Get frame paths and embeddings
            frame_paths = getattr(processing_result, 'frames_paths', [])
            embeddings = processing_result.embeddings

            if len(frame_paths) != len(embeddings):
                self.logger.warning(f"Frame paths ({len(frame_paths)}) and embeddings ({len(embeddings)}) count mismatch")
                return False

            # Prepare frame embedding data
            frame_embeddings = []
            for i, (frame_path, embedding) in enumerate(zip(frame_paths, embeddings)):
                # Extract frame number and timestamp from filename or path
                frame_number, frame_second = self._extract_frame_metadata(frame_path, i)

                frame_data = {
                    'embedding': embedding,
                    'path': str(frame_path),
                    'frame_number': frame_number,
                    'frame_second': frame_second
                }
                frame_embeddings.append(frame_data)

            # Store in Qdrant
            embeddings_service = get_frame_embeddings_service()
            success = await embeddings_service.store_frame_embeddings(
                job_id=job_id,
                platform=platform,
                video_code=video_code,
                frame_embeddings=frame_embeddings
            )

            if success:
                self.logger.info(f"Successfully stored {len(frame_embeddings)} frame embeddings for {platform}/{video_code}")
            else:
                self.logger.error(f"Failed to store frame embeddings for {platform}/{video_code}")

            return success

        except Exception as e:
            self.logger.error(f"Error storing frame embeddings for job {job_id}: {e}")
            return False

    def _parse_source_uri(self, source_uri: str) -> tuple[Optional[str], Optional[str]]:
        """
        Parse source URI to extract platform and video code.

        Expected format: s3://oriane-contents/platform/video_code/video.mp4

        Returns:
            Tuple of (platform, video_code)
        """
        try:
            # Handle S3 URI format
            if source_uri.startswith('s3://'):
                # Remove s3:// prefix and bucket name
                path_parts = source_uri.replace('s3://', '').split('/')
                if len(path_parts) >= 3:
                    # Skip bucket name (oriane-contents)
                    platform = path_parts[1]
                    video_code = path_parts[2]
                    return platform, video_code

            # Handle other URI formats if needed
            self.logger.warning(f"Unsupported source URI format: {source_uri}")
            return None, None

        except Exception as e:
            self.logger.error(f"Error parsing source URI {source_uri}: {e}")
            return None, None

    def _extract_frame_metadata(self, frame_path: Path, frame_index: int) -> tuple[int, float]:
        """
        Extract frame number and timestamp from frame path.

        Expected filename format: frameN_T.Ts.png (e.g., frame1_10.5s.png)

        Returns:
            Tuple of (frame_number, frame_second)
        """
        try:
            filename = frame_path.name

            # Try to parse filename pattern: frameN_T.Ts.png or N_T.T.png
            import re

            # Pattern 1: frameN_T.Ts.png
            pattern1 = re.compile(r'frame(\d+)_([\d.]+)s?\.png')
            match = pattern1.match(filename)
            if match:
                frame_number = int(match.group(1))
                frame_second = float(match.group(2))
                return frame_number, frame_second

            # Pattern 2: N_T.T.png
            pattern2 = re.compile(r'(\d+)_([\d.]+)\.png')
            match = pattern2.match(filename)
            if match:
                frame_number = int(match.group(1))
                frame_second = float(match.group(2))
                return frame_number, frame_second

            # Fallback: use frame index
            self.logger.debug(f"Could not parse frame metadata from {filename}, using index {frame_index}")
            return frame_index, float(frame_index * 0.1)  # Assume 0.1s intervals as fallback

        except Exception as e:
            self.logger.debug(f"Error extracting frame metadata from {frame_path}: {e}")
            return frame_index, float(frame_index * 0.1)

    async def create_job(self, source_uri: str, status: JobStatus = JobStatus.PENDING,
                        progress: int = 0, sdk_result: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """
        Create a new job.

        Args:
            source_uri: URI of the source data/file
            status: Initial job status
            progress: Initial progress percentage
            sdk_result: Optional SDK result data

        Returns:
            Created JobDB instance

        Raises:
            HTTPException: If job creation fails
        """
        try:
            self.logger.info(f"Creating new job with source_uri: {source_uri}")

            # Validate source URI
            if not source_uri or not source_uri.strip():
                raise HTTPException(status_code=400, detail="Source URI is required")

            # Validate progress
            if not (0 <= progress <= 100):
                raise HTTPException(status_code=400, detail="Progress must be between 0 and 100")

            job = await self._retry_operation(
                self.storage.create_job, source_uri, status, progress, sdk_result
            )

            self.logger.info(f"Successfully created job {job['id']}")
            return job

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Failed to create job: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to create job: {str(e)}")

    async def start_job(self, job_id: UUID) -> dict[str, Any]:
        """
        Start job processing using the SDK.

        Args:
            job_id: UUID of the job to start

        Returns:
            Dictionary with job start information

        Raises:
            HTTPException: If job start fails
        """
        try:
            self.logger.info(f"Starting job {job_id}")

            # Get job from storage
            job = await self.storage.get_job_by_id(job_id)
            if not job:
                raise HTTPException(status_code=404, detail="Job not found")

            # Check if job is already running
            if job["status"] == JobStatus.RUNNING.value:
                raise HTTPException(status_code=400, detail="Job is already running")

            if job["status"] == JobStatus.COMPLETED.value:
                raise HTTPException(status_code=400, detail="Job is already completed")

            # Update job status to running
            await self.storage.update_job(job_id, status=JobStatus.RUNNING.value)

            # Get SDK instance and start processing
            sdk = await get_sdk()

            try:
                # Process the source URI using the SDK
                result = await sdk.process_video_async(job["source_uri"])

                # Map result to dictionary format
                result_dict = map_processing_result_to_dict(result)

                # Update job with results
                if result.success:
                    # Store frame embeddings in Qdrant watched_frames collection
                    await self._store_frame_embeddings(job_id, job["source_uri"], result)

                    await self.storage.update_job(job_id,
                                         status=JobStatus.COMPLETED.value,
                                         progress=100,
                                         sdk_result=result_dict)
                    self.logger.info(f"Job {job_id} completed successfully")
                else:
                    await self.storage.update_job(job_id,
                                         status=JobStatus.FAILED.value,
                                         sdk_result=result_dict)
                    self.logger.error(f"Job {job_id} failed: {result.error_message}")

                return {
                    "job_id": job_id,
                    "status": "started",
                    "message": "Job processing initiated"
                }

            except OrianeExtractionError as e:
                # Handle SDK-specific errors
                await self.storage.update_job(job_id, status=JobStatus.FAILED.value)
                self.logger.error(f"SDK error for job {job_id}: {str(e)}")
                raise HTTPException(status_code=422, detail=f"SDK processing error: {str(e)}")

        except HTTPException:
            raise
        except Exception as e:
            # Update job status to failed on unexpected errors
            try:
                await self.storage.update_job(job_id, status=JobStatus.FAILED.value)
            except:
                pass  # Don't mask the original error

            self.logger.error(f"Failed to start job {job_id}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to start job: {str(e)}")

    async def stop_job(self, job_id: UUID) -> dict[str, Any]:
        """
        Stop job processing.

        Args:
            job_id: UUID of the job to stop

        Returns:
            Dictionary with job stop information

        Raises:
            HTTPException: If job stop fails
        """
        try:
            self.logger.info(f"Stopping job {job_id}")

            # Get job from storage
            job = await self.storage.get_job_by_id(job_id)
            if not job:
                raise HTTPException(status_code=404, detail="Job not found")

            # Check if job can be stopped
            if job["status"] not in [JobStatus.RUNNING.value, JobStatus.PENDING.value]:
                raise HTTPException(
                    status_code=400,
                    detail=f"Job cannot be stopped. Current status: {job['status']}"
                )

            # For now, we just update the status since the SDK doesn't have explicit stop functionality
            # In a real implementation, you might need to track running processes and cancel them
            await self.storage.update_job(job_id, status=JobStatus.FAILED.value)

            self.logger.info(f"Job {job_id} stopped")

            return {
                "job_id": job_id,
                "status": "stopped",
                "message": "Job processing stopped"
            }

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Failed to stop job {job_id}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to stop job: {str(e)}")

    async def delete_job(self, job_id: UUID) -> bool:
        """
        Delete a job from the repository.

        Args:
            job_id: UUID of the job to delete

        Returns:
            True if job was deleted successfully

        Raises:
            HTTPException: If job deletion fails
        """
        try:
            self.logger.info(f"Deleting job {job_id}")

            # Check if job exists before deleting
            job = await self.storage.get_job_by_id(job_id)
            if not job:
                raise HTTPException(status_code=404, detail="Job not found")

            # Prevent deletion of running jobs
            if job["status"] == JobStatus.RUNNING.value:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot delete a running job. Stop it first."
                )

            deleted = await self._retry_operation(self.storage.delete_job, job_id)

            if not deleted:
                raise HTTPException(status_code=404, detail="Job not found for deletion")

            self.logger.info(f"Job {job_id} deleted successfully")
            return deleted

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Failed to delete job {job_id}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to delete job: {str(e)}")

    async def get_status(self, job_id: UUID) -> dict[str, Any]:
        """
        Get detailed job status information.

        Args:
            job_id: UUID of the job to retrieve status for

        Returns:
            Dictionary with detailed job status

        Raises:
            HTTPException: If status retrieval fails
        """
        try:
            self.logger.info(f"Retrieving status for job {job_id}")

            job = await self._retry_operation(self.storage.get_job_by_id, job_id)

            if not job:
                raise HTTPException(status_code=404, detail="Job not found")

            status = {
                "job_id": job["id"],
                "source_uri": job["source_uri"],
                "status": job["status"],
                "progress": job["progress"],
                "created_at": job["created_at"],
                "updated_at": job["updated_at"],
                "sdk_result": job["sdk_result"]
            }

            self.logger.info(f"Retrieved status for job {job_id}")
            return status

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Failed to get status for job {job_id}: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to get job status: {str(e)}")

    async def list_jobs(self, limit: int = 100, offset: int = 0,
                       status_filter: Optional[str] = None) -> tuple[list[dict[str, Any]], int]:
        """
        List jobs with optional filtering and pagination.

        Args:
            limit: Maximum number of jobs to return
            offset: Number of jobs to skip
            status_filter: Optional status filter

        Returns:
            Tuple of (list of job dictionaries, total count)

        Raises:
            HTTPException: If job listing fails
        """
        try:
            self.logger.info(f"Listing jobs with limit={limit}, offset={offset}, status_filter={status_filter}")

            if status_filter:
                # Validate status filter
                try:
                    JobStatus(status_filter)
                except ValueError:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid status filter: {status_filter}"
                    )

            jobs, total = await self._retry_operation(
                self.storage.list_jobs,
                limit=limit,
                offset=offset,
                status_filter=status_filter
            )

            # Convert jobs to expected format
            job_dicts = []
            for job in jobs:
                job_dict = {
                    "job_id": job["id"],
                    "source_uri": job["source_uri"],
                    "status": job["status"],
                    "progress": job["progress"],
                    "created_at": job["created_at"],
                    "updated_at": job["updated_at"],
                    "has_sdk_result": job["sdk_result"] is not None
                }
                job_dicts.append(job_dict)

            self.logger.info(f"Retrieved {len(job_dicts)} jobs out of {total} total")
            return job_dicts, total

        except HTTPException:
            raise
        except Exception as e:
            self.logger.error(f"Failed to list jobs: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to list jobs: {str(e)}")


# Global service instance for dependency injection
_job_service: Optional[JobService] = None


def get_job_service() -> JobService:
    """
    Factory function to get JobService instance.

    Returns:
        JobService instance
    """
    global _job_service

    if _job_service is None:
        _job_service = JobService()

    return _job_service
