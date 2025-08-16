"""service_utils.py – Shared helpers for ETL service wiring."""

from __future__ import annotations

import sys
from typing import Optional, List
from pathlib import Path

from clients.rabbitmq_client import create_client as create_mq_client
from clients.s3_client import S3Client


def create_rabbitmq_consumer(config) -> any:
    """Create a RabbitMQ consumer client from a config with standard fields."""
    host = getattr(config, "rabbitmq_host", None) or getattr(config, "mq_host")
    port = getattr(config, "rabbitmq_port", None) or getattr(config, "mq_port")
    username = getattr(config, "rabbitmq_username", None) or getattr(config, "mq_user")
    password = getattr(config, "rabbitmq_password", None) or getattr(config, "mq_pass")
    vhost = getattr(config, "rabbitmq_vhost", "/") or getattr(config, "mq_vhost", "/")
    protocol = getattr(config, "rabbitmq_protocol", None)
    queue_name = getattr(config, "rabbitmq_queue_name")
    dlq_exchange_name = getattr(config, "rabbitmq_dlq_exchange_name")
    return create_mq_client(
        host=host,
        protocol=protocol,
        virtual_host=vhost,
        port=port,
        username=username,
        password=password,
        queue_name=queue_name,
        dlq_exchange_name=dlq_exchange_name,
        max_retries=getattr(config, "rabbitmq_max_retries", 0),
        retry_ttl_base=getattr(config, "rabbitmq_retry_ttl_base", 60000),
        retry_ttl_multiplier=getattr(config, "rabbitmq_retry_ttl_multiplier", 2.0),
        retry_ttl_max=getattr(config, "rabbitmq_retry_ttl_max", 300000),
    )


def connect_or_exit(client, logger, critical_message: str, **log_context) -> None:
    """Connect a messaging client; on failure, log critical and exit(1)."""
    if not client.connect():
        try:
            logger.critical(critical_message, **log_context)
        except Exception:
            logger.critical(critical_message)
        sys.exit(1)


def create_s3_client(config, bucket_name: str) -> S3Client:
    """Create an S3Client from a config with standard AWS/S3 fields."""
    return S3Client(
        bucket_name=bucket_name,
        region=getattr(config, "s3_region", getattr(config, "aws_region", "us-east-1")),
        endpoint_url=getattr(config, "s3_endpoint_url", None),
        access_key=getattr(config, "aws_access_key_id", getattr(config, "aws_access_key", None)),
        secret_key=getattr(config, "aws_secret_access_key", getattr(config, "aws_secret_key", None)),
    )


def first_key(d: dict, keys) -> Optional[object]:
    for k in keys:
        if k in d:
            return d[k]
    return None


def normalize_incoming_message(raw) -> List[dict]:
    import json as _json
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, str):
        try:
            parsed = _json.loads(raw)
        except Exception:
            return []
        return normalize_incoming_message(parsed)
    if isinstance(raw, dict):
        for wrapper_key in ("items", "messages", "records", "batch"):
            inner = raw.get(wrapper_key)
            if isinstance(inner, list):
                return normalize_incoming_message(inner)
        for embed_key in ("message", "data", "payload"):
            embedded = raw.get(embed_key)
            if isinstance(embedded, dict):
                return [embedded]
            if isinstance(embedded, str):
                try:
                    parsed = _json.loads(embedded)
                    if isinstance(parsed, dict):
                        return [parsed]
                    if isinstance(parsed, list):
                        return normalize_incoming_message(parsed)
                except Exception:
                    pass
        return [raw]
    return []


def create_temp_dir(base_dir: Path, prefix: str) -> Path:
    import tempfile
    return Path(tempfile.mkdtemp(prefix=prefix, dir=base_dir))


def safe_unlink(path: Path) -> None:
    try:
        if path and path.exists():
            path.unlink()
    except Exception:
        pass


def safe_rmtree(path: Path) -> None:
    try:
        if path and path.exists():
            import shutil
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def download_first_available(s3_client: S3Client, bucket: str, keys: List[str], local_path: str, logger) -> str:
    last_error = None
    for key in keys:
        try:
            logger.info("Downloading from S3", s3_key=key, local_path=local_path)
            s3_client.download_file(bucket=bucket, key=key, local_path=local_path)
            return key
        except Exception as e:
            last_error = e
            try:
                logger.warning("Candidate failed", s3_key=key, error=str(e))
            except Exception:
                pass
            continue
    if last_error:
        raise last_error
    raise FileNotFoundError("No valid S3 key candidate could be downloaded")


