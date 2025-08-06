"""s3_utils.py – S3 storage utilities

Provides utilities for uploading and downloading files from S3,
with support for both AWS S3 and MinIO.
"""

import logging
from pathlib import Path
from typing import Optional, Dict, Any

try:
    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError
    S3_AVAILABLE = True
except ImportError:
    S3_AVAILABLE = False
    boto3 = None  # type: ignore

logger = logging.getLogger(__name__)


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
            endpoint_url: Custom endpoint URL (for MinIO)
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
            
        except NoCredentialsError:
            logger.error("AWS credentials not found")
            self.client = None
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == '404':
                logger.error(f"Bucket {bucket_name} does not exist")
            else:
                logger.error(f"Failed to connect to S3: {e}")
            self.client = None
        except Exception as e:
            logger.error(f"Failed to initialize S3 client: {e}")
            self.client = None

    def upload_file(
        self,
        file_path: Path,
        s3_key: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> bool:
        """Upload a file to S3.
        
        Args:
            file_path: Local file path
            s3_key: S3 object key (defaults to file name)
            metadata: Optional metadata to attach
            
        Returns:
            True if upload successful
        """
        if not self.client:
            logger.warning("S3 client not initialized")
            return False

        if not file_path.exists():
            logger.error(f"File not found: {file_path}")
            return False

        s3_key = s3_key or file_path.name

        try:
            extra_args = {}
            if metadata:
                extra_args['Metadata'] = metadata

            self.client.upload_file(
                str(file_path),
                self.bucket_name,
                s3_key,
                ExtraArgs=extra_args if extra_args else None,
            )
            
            logger.info(f"Uploaded {file_path.name} to s3://{self.bucket_name}/{s3_key}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to upload {file_path.name}: {e}")
            return False

    def download_file(
        self,
        s3_key: str,
        local_path: Optional[Path] = None,
    ) -> Optional[Path]:
        """Download a file from S3.
        
        Args:
            s3_key: S3 object key
            local_path: Local path to save file (defaults to temp)
            
        Returns:
            Path to downloaded file or None if failed
        """
        if not self.client:
            logger.warning("S3 client not initialized")
            return None

        if not local_path:
            local_path = Path("/tmp") / s3_key.split('/')[-1]

        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            
            self.client.download_file(
                self.bucket_name,
                s3_key,
                str(local_path),
            )
            
            logger.info(f"Downloaded s3://{self.bucket_name}/{s3_key} to {local_path}")
            return local_path
            
        except Exception as e:
            logger.error(f"Failed to download {s3_key}: {e}")
            return None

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


class MockS3Client:
    """Mock S3 client for testing."""

    def __init__(self, bucket_name: str, **kwargs):
        """Initialize mock client."""
        self.bucket_name = bucket_name
        self.files: Dict[str, bytes] = {}
        logger.info(f"Using mock S3 client for bucket: {bucket_name}")

    def upload_file(
        self,
        file_path: Path,
        s3_key: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> bool:
        """Mock upload."""
        if not file_path.exists():
            return False
        
        s3_key = s3_key or file_path.name
        self.files[s3_key] = file_path.read_bytes()
        logger.debug(f"Mock uploaded {file_path.name} to {s3_key}")
        return True

    def download_file(
        self,
        s3_key: str,
        local_path: Optional[Path] = None,
    ) -> Optional[Path]:
        """Mock download."""
        if s3_key not in self.files:
            return None
        
        if not local_path:
            local_path = Path("/tmp") / s3_key.split('/')[-1]
        
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(self.files[s3_key])
        logger.debug(f"Mock downloaded {s3_key} to {local_path}")
        return local_path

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
