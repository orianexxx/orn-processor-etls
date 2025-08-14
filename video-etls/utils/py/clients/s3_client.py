"""s3_utils.py – S3 storage utilities

Provides utilities for uploading and downloading files from S3,
with support for AWS S3 and generic S3-compatible endpoints.
"""

import logging
import os
from pathlib import Path
from typing import Optional, Dict, Any, List

try:
    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError
    S3_AVAILABLE = True
except ImportError:
    S3_AVAILABLE = False
    boto3 = None  # type: ignore

logger = logging.getLogger(__name__)


# Custom Exceptions
class S3UtilsError(Exception):
    """Base exception for S3 utilities."""
    pass


class S3ConnectionError(S3UtilsError):
    """Raised when connection to S3 fails."""
    pass


class S3UploadError(S3UtilsError):
    """Raised when upload to S3 fails."""
    pass


class S3DownloadError(S3UtilsError):
    """Raised when download from S3 fails."""
    pass


class S3FileNotFoundError(S3UtilsError):
    """Raised when file is not found in S3."""
    pass


class S3CredentialsError(S3UtilsError):
    """Raised when AWS credentials are not found or invalid."""
    pass


class S3Client:
    """Client for S3 storage operations."""

    def __init__(
        self,
        bucket_name: str,
        region: str = "us-east-1",
        endpoint_url: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
    ):
        """Initialize S3 client.
        
        Args:
            bucket_name: S3 bucket name
            region: AWS region
            endpoint_url: Custom endpoint URL (S3-compatible)
            access_key: AWS access key ID
            secret_key: AWS secret access key
        """
        self.bucket_name = bucket_name
        self.region = region
        self.endpoint_url = endpoint_url
        
        if not S3_AVAILABLE:
            logger.warning("boto3 not available - S3 operations disabled")
            self.client = None
            return

        try:
            if access_key and secret_key:
                self.client = boto3.client(
                    's3',
                    region_name=region,
                    endpoint_url=endpoint_url,
                    aws_access_key_id=access_key,
                    aws_secret_access_key=secret_key,
                )
            else:
                # Use default credentials (IAM role, ~/.aws/credentials, etc.)
                self.client = boto3.client(
                    's3',
                    region_name=region,
                    endpoint_url=endpoint_url,
                )
            
            # Verify bucket exists
            self.client.head_bucket(Bucket=bucket_name)
            logger.info(f"Connected to S3 bucket: {bucket_name}")
            
        except NoCredentialsError as e:
            logger.error("AWS credentials not found")
            self.client = None
            raise S3CredentialsError("AWS credentials not found") from e
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == '404':
                logger.error(f"Bucket {bucket_name} does not exist")
                raise S3ConnectionError(f"Bucket {bucket_name} does not exist") from e
            else:
                logger.error(f"Failed to connect to S3: {e}")
                raise S3ConnectionError(f"Failed to connect to S3: {e}") from e
        except Exception as e:
            logger.error(f"Failed to initialize S3 client: {e}")
            self.client = None
            raise S3ConnectionError(f"Failed to initialize S3 client: {e}") from e

    def upload_file(
        self,
        local_path: str,
        bucket: str,
        key: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        """Upload a file to S3.
        
        Args:
            local_path: Absolute local file path
            bucket: S3 bucket name
            key: S3 object key
            metadata: Optional metadata to attach
            
        Raises:
            S3UploadError: If upload fails
            FileNotFoundError: If local file doesn't exist
        """
        if not self.client:
            raise S3ConnectionError("S3 client not initialized")

        # Convert to absolute path
        abs_path = os.path.abspath(local_path)
        file_path = Path(abs_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {abs_path}")

        try:
            extra_args = {}
            if metadata:
                extra_args['Metadata'] = metadata

            self.client.upload_file(
                abs_path,
                bucket,
                key,
                ExtraArgs=extra_args if extra_args else None,
            )
            
            logger.info(f"Uploaded {abs_path} to s3://{bucket}/{key}")
            
        except ClientError as e:
            error_msg = f"Failed to upload {abs_path} to s3://{bucket}/{key}: {e}"
            logger.error(error_msg)
            raise S3UploadError(error_msg) from e
        except Exception as e:
            error_msg = f"Unexpected error uploading {abs_path}: {e}"
            logger.error(error_msg)
            raise S3UploadError(error_msg) from e

    def download_file(
        self,
        bucket: str,
        key: str,
        local_path: str,
    ) -> None:
        """Download a file from S3.
        
        Args:
            bucket: S3 bucket name
            key: S3 object key
            local_path: Absolute local path to save file
            
        Raises:
            S3DownloadError: If download fails
            S3FileNotFoundError: If file doesn't exist in S3
        """
        if not self.client:
            raise S3ConnectionError("S3 client not initialized")

        # Convert to absolute path
        abs_path = os.path.abspath(local_path)
        path_obj = Path(abs_path)
        
        try:
            # Create parent directories if they don't exist
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            
            self.client.download_file(
                bucket,
                key,
                abs_path,
            )
            
            logger.info(f"Downloaded s3://{bucket}/{key} to {abs_path}")
            
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')
            if error_code == '404':
                error_msg = f"File not found in S3: s3://{bucket}/{key}"
                logger.error(error_msg)
                raise S3FileNotFoundError(error_msg) from e
            else:
                error_msg = f"Failed to download s3://{bucket}/{key} to {abs_path}: {e}"
                logger.error(error_msg)
                raise S3DownloadError(error_msg) from e
        except Exception as e:
            error_msg = f"Unexpected error downloading s3://{bucket}/{key}: {e}"
            logger.error(error_msg)
            raise S3DownloadError(error_msg) from e

    def file_exists(self, s3_key: str) -> bool:
        """Check if a file exists in S3.
        
        Args:
            s3_key: S3 object key
            
        Returns:
            True if file exists
        """
        if not self.client:
            return False

        try:
            self.client.head_object(Bucket=self.bucket_name, Key=s3_key)
            return True
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                return False
            logger.error(f"Error checking file existence: {e}")
            return False

    def head_object(self, bucket: str, key: str) -> Optional[Dict[str, Any]]:
        """Get object metadata (e.g., ETag) if it exists.
        Returns None if not found."""
        if not self.client:
            return None
        try:
            return self.client.head_object(Bucket=bucket, Key=key)
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                return None
            logger.error(f"Error in head_object for s3://{bucket}/{key}: {e}")
            return None

    def delete_file(self, s3_key: str) -> bool:
        """Delete a file from S3.
        
        Args:
            s3_key: S3 object key
            
        Returns:
            True if deletion successful
        """
        if not self.client:
            logger.warning("S3 client not initialized")
            return False

        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=s3_key)
            logger.info(f"Deleted s3://{self.bucket_name}/{s3_key}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete {s3_key}: {e}")
            return False

    def prefix_exists(self, bucket: str, prefix: str) -> bool:
        """Return True if there is at least one object under the given prefix."""
        if not self.client:
            return False
        try:
            resp = self.client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1)
            return bool(resp.get("KeyCount", 0))
        except Exception as e:
            logger.error(f"Failed to list prefix s3://{bucket}/{prefix}: {e}")
            return False

    def delete_prefix(self, bucket: str, prefix: str) -> int:
        """Delete all objects under a prefix. Returns number of deleted objects."""
        if not self.client:
            logger.warning("S3 client not initialized")
            return 0
        try:
            paginator = self.client.get_paginator('list_objects_v2')
            deleted_total = 0
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                contents = page.get('Contents') or []
                if not contents:
                    continue
                # Batch delete up to 1000 keys per request
                batch: List[Dict[str, str]] = []
                for obj in contents:
                    key = obj.get('Key')
                    if not key:
                        continue
                    batch.append({'Key': key})
                    if len(batch) == 1000:
                        resp = self.client.delete_objects(Bucket=bucket, Delete={'Objects': batch})
                        deleted_total += len(resp.get('Deleted', []))
                        batch = []
                if batch:
                    resp = self.client.delete_objects(Bucket=bucket, Delete={'Objects': batch})
                    deleted_total += len(resp.get('Deleted', []))
            if deleted_total > 0:
                logger.info(f"Deleted {deleted_total} objects under s3://{bucket}/{prefix}")
            return deleted_total
        except Exception as e:
            logger.error(f"Failed to delete prefix s3://{bucket}/{prefix}: {e}")
            return 0

    def generate_presigned_url(
        self,
        s3_key: str,
        expiration: int = 3600,
    ) -> Optional[str]:
        """Generate a presigned URL for temporary access.
        
        Args:
            s3_key: S3 object key
            expiration: URL expiration time in seconds
            
        Returns:
            Presigned URL or None if failed
        """
        if not self.client:
            logger.warning("S3 client not initialized")
            return None

        try:
            url = self.client.generate_presigned_url(
                'get_object',
                Params={'Bucket': self.bucket_name, 'Key': s3_key},
                ExpiresIn=expiration,
            )
            return url
        except Exception as e:
            logger.error(f"Failed to generate presigned URL: {e}")
            return None

    def copy_object(self, src_bucket: str, src_key: str, dest_bucket: str, dest_key: str) -> None:
        """Server-side copy from src to dest without downloading locally."""
        if not self.client:
            raise S3ConnectionError("S3 client not initialized")
        try:
            self.client.copy(
                CopySource={"Bucket": src_bucket, "Key": src_key},
                Bucket=dest_bucket,
                Key=dest_key,
            )
            logger.info(f"Copied s3://{src_bucket}/{src_key} to s3://{dest_bucket}/{dest_key}")
        except Exception as e:
            raise S3UploadError(f"Failed to copy s3://{src_bucket}/{src_key} to s3://{dest_bucket}/{dest_key}: {e}")


class MockS3Client:
    """Mock S3 client for testing."""

    def __init__(self, bucket_name: str, **kwargs):
        """Initialize mock client."""
        self.bucket_name = bucket_name
        self.files: Dict[str, bytes] = {}
        logger.info(f"Using mock S3 client for bucket: {bucket_name}")

    def upload_file(
        self,
        local_path: str,
        bucket: str,
        key: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        """Mock upload."""
        # Convert to absolute path
        abs_path = os.path.abspath(local_path)
        file_path = Path(abs_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {abs_path}")
        
        self.files[key] = file_path.read_bytes()
        logger.debug(f"Mock uploaded {abs_path} to s3://{bucket}/{key}")

    def download_file(
        self,
        bucket: str,
        key: str,
        local_path: str,
    ) -> None:
        """Mock download."""
        if key not in self.files:
            raise S3FileNotFoundError(f"File not found in mock S3: {key}")
        
        # Convert to absolute path
        abs_path = os.path.abspath(local_path)
        path_obj = Path(abs_path)
        
        path_obj.parent.mkdir(parents=True, exist_ok=True)
        path_obj.write_bytes(self.files[key])
        logger.debug(f"Mock downloaded s3://{bucket}/{key} to {abs_path}")

    def file_exists(self, s3_key: str) -> bool:
        """Mock file exists check."""
        return s3_key in self.files

    def delete_file(self, s3_key: str) -> bool:
        """Mock delete."""
        if s3_key in self.files:
            del self.files[s3_key]
            logger.debug(f"Mock deleted {s3_key}")
            return True
        return False

    def prefix_exists(self, bucket: str, prefix: str) -> bool:
        """Mock prefix exists check."""
        for key in self.files.keys():
            if key.startswith(prefix):
                return True
        return False

    def delete_prefix(self, bucket: str, prefix: str) -> int:
        """Mock delete prefix."""
        to_delete = [k for k in list(self.files.keys()) if k.startswith(prefix)]
        for k in to_delete:
            del self.files[k]
        return len(to_delete)

    def generate_presigned_url(
        self,
        s3_key: str,
        expiration: int = 3600,
    ) -> Optional[str]:
        """Mock presigned URL generation."""
        if s3_key in self.files:
            return f"https://mock-s3.example.com/{self.bucket_name}/{s3_key}?expires={expiration}"
        return None


def create_client(
    bucket_name: Optional[str] = None,
    use_mock: bool = False,
    **kwargs
) -> Optional[S3Client]:
    """Factory function to create appropriate S3 client.
    
    Args:
        bucket_name: S3 bucket name
        use_mock: Force use of mock client
        **kwargs: Additional client parameters
        
    Returns:
        S3Client, MockS3Client, or None if no bucket configured
    """
    if not bucket_name:
        logger.info("No S3 bucket configured")
        return None
    
    if use_mock or not S3_AVAILABLE:
        return MockS3Client(bucket_name, **kwargs)
    
    return S3Client(bucket_name, **kwargs)
