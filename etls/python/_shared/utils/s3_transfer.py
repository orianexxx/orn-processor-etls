"""s3_transfer.py – Shared S3 transfer helpers for ETLs.

Provides a small `S3TransferManager` that wraps download/upload/copy operations
with minimal policy: input/output buckets from config, candidate input keys,
and optional server-side copy for bypass workflows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, Optional
import tempfile

# Import S3Client using importlib to avoid path conflicts
import importlib.util
from pathlib import Path

_current_dir = Path(__file__).parent
_shared_dir = _current_dir.parent
_s3_client_spec = importlib.util.spec_from_file_location(
    "s3_client", _shared_dir / "clients" / "s3_client.py"
)
_s3_client_module = importlib.util.module_from_spec(_s3_client_spec)
_s3_client_spec.loader.exec_module(_s3_client_module)

S3Client = _s3_client_module.S3Client


class S3OperationError(RuntimeError):
    """Raised when S3 operations fail."""


class S3TransferManager:
    """Shared S3 transfer manager used by multiple ETLs.

    This class expects pre-configured `S3Client` instances for download/upload.
    Bucket names are taken from those clients unless overridden via parameters.
    """

    def __init__(self, download_client: S3Client, upload_client: S3Client):
        self.download_client = download_client
        self.upload_client = upload_client

    def try_download_first(
        self,
        candidate_keys: Iterable[str],
        local_path: Path,
        input_bucket: Optional[str] = None,
    ) -> str:
        """Try downloading the first existing key from candidates.

        Returns the successful key or raises S3OperationError.
        """
        last_error: Optional[Exception] = None
        for key in candidate_keys:
            try:
                self.download_client.download_file(
                    bucket=input_bucket
                    or getattr(self.download_client, "bucket_name", None),
                    key=key,
                    local_path=str(local_path),
                )
                return key
            except Exception as e:  # noqa: BLE001 – pass through original error later
                last_error = e
                continue
        raise S3OperationError(f"No valid input key could be downloaded: {last_error}")

    def upload(
        self,
        local_path: Path,
        s3_key: str,
        output_bucket: Optional[str] = None,
    ) -> None:
        target_bucket = output_bucket or getattr(
            self.upload_client, "bucket_name", None
        )
        self.upload_client.upload_file(
            local_path=str(local_path), bucket=target_bucket, key=s3_key
        )

    def copy_object(
        self,
        input_key: str,
        output_key: str,
        input_bucket: Optional[str] = None,
        output_bucket: Optional[str] = None,
    ) -> None:
        """Server-side copy with fallback to download+upload."""
        src_bucket = input_bucket or getattr(self.download_client, "bucket_name", None)
        dst_bucket = output_bucket or getattr(self.upload_client, "bucket_name", None)

        try:
            self.upload_client.copy_object(
                src_bucket=src_bucket,
                src_key=input_key,
                dest_bucket=dst_bucket,
                dest_key=output_key,
            )
        except Exception:
            # Fall back to local copy
            temp_path = Path(tempfile.mkdtemp()) / "s3_transfer.tmp"
            try:
                self.download_client.download_file(
                    bucket=src_bucket,
                    key=input_key,
                    local_path=str(temp_path),
                )
                self.upload_client.upload_file(
                    local_path=str(temp_path),
                    bucket=dst_bucket,
                    key=output_key,
                )
            finally:
                if temp_path.exists():
                    try:
                        temp_path.unlink()
                    except Exception:
                        pass
