"""main.py – video cropper service entry point

Main entry point for the video cropper ETL service.
Runs in service mode consuming messages from queue with job-based lifecycle.
"""

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
candidate_utils_paths = [
    project_root / "utils" / "py",
    project_root.parent / "utils" / "py",
    project_root.parent.parent / "utils" / "py",
]
for _p in candidate_utils_paths:
    if _p.exists():
        sys.path.insert(0, str(_p))
        break

from config.config import ServiceConfig
from src.border_crop import BorderCropProcessor
from clients.rabbitmq_client import create_client as create_mq_client
from clients.s3_client import S3Client


# Platform and service identifiers
PLATFORM_ID = "oriane"
SERVICE_ID = "video-cropper"
SERVICE_VERSION = "1.0.0"

# Valid platforms and code patterns for S3 path validation
VALID_PLATFORMS = {"youtube", "vimeo", "instagram", "tiktok", "facebook", "twitter", "oriane"}
CODE_PATTERN = re.compile(r'^[a-zA-Z0-9_-]+$')  # Alphanumeric, underscore, and hyphen only
MAX_CODE_LENGTH = 100  # Maximum length for code value


class StructuredLogger:
    """Structured logger with platform and service identifiers."""
    
    def __init__(self, name: str, platform: str = PLATFORM_ID, service: str = SERVICE_ID):
        self.logger = logging.getLogger(name)
        self.platform = platform
        self.service = service
        self.version = SERVICE_VERSION
    
    def _format_message(self, message: str, **kwargs) -> str:
        """Format message with structured data."""
        context = {
            "platform": self.platform,
            "service": self.service,
            "version": self.version,
            **kwargs
        }
        context_str = " ".join([f"{k}={v}" for k, v in context.items() if v is not None])
        return f"[{context_str}] {message}"
    
    def debug(self, message: str, **kwargs):
        self.logger.debug(self._format_message(message, **kwargs))
    
    def info(self, message: str, **kwargs):
        self.logger.info(self._format_message(message, **kwargs))
    
    def warning(self, message: str, **kwargs):
        self.logger.warning(self._format_message(message, **kwargs))
    
    def error(self, message: str, **kwargs):
        self.logger.error(self._format_message(message, **kwargs))
    
    def critical(self, message: str, **kwargs):
        self.logger.critical(self._format_message(message, **kwargs))


def sanitize_s3_key_component(component: str) -> str:
    """Sanitize S3 key component to prevent path traversal.
    
    Args:
        component: Component to sanitize
        
    Returns:
        Sanitized component
        
    Raises:
        ValueError: If component contains invalid characters
    """
    # Remove any path traversal attempts
    if '..' in component or '/' in component or '\\' in component:
        raise ValueError(f"Invalid S3 key component: contains path traversal characters")
    
    # Remove leading/trailing whitespace
    component = component.strip()
    
    # Ensure component is not empty
    if not component:
        raise ValueError("S3 key component cannot be empty")
    
    return component


def validate_platform_code(platform: str, code: str) -> Tuple[str, str]:
    """Validate and sanitize platform and code values.
    
    Args:
        platform: Platform identifier
        code: Video/content code
        
    Returns:
        Tuple of (sanitized_platform, sanitized_code)
        
    Raises:
        ValueError: If platform or code is invalid
    """
    # Validate platform
    platform = platform.lower().strip()
    if platform not in VALID_PLATFORMS:
        raise ValueError(f"Invalid platform: {platform}. Must be one of: {', '.join(VALID_PLATFORMS)}")
    
    # Validate code
    code = code.strip()
    if not code:
        raise ValueError("Code cannot be empty")
    
    if len(code) > MAX_CODE_LENGTH:
        raise ValueError(f"Code too long: {len(code)} characters (max: {MAX_CODE_LENGTH})")
    
    if not CODE_PATTERN.match(code):
        raise ValueError(f"Invalid code format: {code}. Must contain only alphanumeric characters, underscores, and hyphens")
    
    # Sanitize for S3 usage
    sanitized_platform = sanitize_s3_key_component(platform)
    sanitized_code = sanitize_s3_key_component(code)
    
    return sanitized_platform, sanitized_code


def parse_s3_input_path(s3_key: str) -> Tuple[str, str]:
    """Parse S3 input path to extract platform and code.
    
    Expected format: oriane-contents/<platform>/<code>/video.mp4
    
    Args:
        s3_key: S3 key to parse
        
    Returns:
        Tuple of (platform, code)
        
    Raises:
        ValueError: If path format is invalid
    """
    # Remove leading/trailing slashes
    s3_key = s3_key.strip('/')
    
    # Split path components
    parts = s3_key.split('/')
    
    # Validate path structure (should have at least 3 parts: platform/code/filename)
    if len(parts) < 3:
        raise ValueError(f"Invalid S3 input path format: {s3_key}. Expected: <platform>/<code>/video.mp4")
    
    platform = parts[0]
    code = parts[1]
    
    # Validate and sanitize
    return validate_platform_code(platform, code)


def build_s3_output_path(platform: str, code: str, filename: str = "video.mp4") -> str:
    """Build S3 output path with validated components.
    
    Output format: <platform>/<code>/video.mp4
    
    Args:
        platform: Platform identifier
        code: Video/content code
        filename: Output filename (default: video.mp4)
        
    Returns:
        S3 key for output
        
    Raises:
        ValueError: If any component is invalid
    """
    # Validate and sanitize platform and code
    platform, code = validate_platform_code(platform, code)
    
    # Sanitize filename
    filename = sanitize_s3_key_component(filename)
    
    # Build path
    return f"{platform}/{code}/{filename}"


def setup_logging(log_level: str = "INFO") -> None:
    """Configure logging for the service."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def process_single_video(
    processor: BorderCropProcessor,
    input_path: Path,
    output_dir: Path,
    s3_upload_client: Optional[S3Client],
    upload_key: str,
    logger: StructuredLogger,
    video_id: str,
) -> Dict[str, Any]:
    """Process a single video file with comprehensive error handling.
    
    Args:
        processor: BorderCropProcessor instance
        input_path: Input video path
        output_dir: Output directory
        s3_upload_client: S3 client for uploading to oriane-crops
        upload_key: S3 key for upload (full path)
        logger: Structured logger instance
        video_id: Video identifier for logging
        
    Returns:
        Processing result dictionary
    """
    result = {
        "input": str(input_path),
        "status": "failed",
        "output": None,
        "s3_key": None,
        "error": None,
    }
    
    output_path = None
    
    try:
        # Process video
        output_path = output_dir / input_path.name
        logger.info(f"Starting crop processing", video_id=video_id, input_file=str(input_path))
        
        processed_path = processor.crop_video(input_path, output_path)
        result["output"] = str(processed_path)
        result["status"] = "success"
        
        logger.info(f"Crop processing completed", video_id=video_id, output_file=str(processed_path))
        
        # Upload to S3
        if s3_upload_client and processed_path.exists():
            logger.info(f"Uploading to S3", video_id=video_id, s3_key=upload_key)
            
            # Use the configured output bucket from the upload client
            target_bucket = getattr(s3_upload_client, "bucket_name", None) or "oriane-crops"
            s3_upload_client.upload_file(
                local_path=str(processed_path),
                bucket=target_bucket,
                key=upload_key
            )
            result["s3_key"] = upload_key
            logger.info(f"S3 upload completed", video_id=video_id, s3_key=upload_key)
                
    except Exception as e:
        error_msg = str(e)
        error_trace = traceback.format_exc()
        logger.error(
            f"Failed to process video",
            video_id=video_id,
            error=error_msg,
            traceback=error_trace
        )
        result["error"] = error_msg
    finally:
        # Cleanup output file if it exists
        if output_path and output_path.exists():
            try:
                output_path.unlink()
                logger.debug(f"Cleaned up output file", video_id=video_id, file=str(output_path))
            except Exception as e:
                logger.warning(f"Failed to cleanup output file", video_id=video_id, file=str(output_path), error=str(e))
    
    return result


def service_mode(config: ServiceConfig, message_limit: Optional[int] = None) -> None:
    """Run in service mode with job-based lifecycle.
    
    Args:
        config: Service configuration
        message_limit: Optional limit on number of messages to process (for job-based lifecycle)
    """
    logger = StructuredLogger("video-cropper")
    logger.info("Initializing video cropper service", message_limit=message_limit)
    
    # Initialize processor
    processor = BorderCropProcessor(config)
    
    if not processor.is_available():
        logger.critical("ffmpeg not available")
        sys.exit(1)
    
    # Initialize clients with DLQ support
    mq_client = create_mq_client(
        host=config.rabbitmq_host,
        protocol=getattr(config, "rabbitmq_protocol", None),
        virtual_host=getattr(config, "rabbitmq_vhost", "/"),
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=config.rabbitmq_queue,
        enable_dlq=config.rabbitmq_enable_dlq,
        dlq_name=config.rabbitmq_dlq_name,
        dlq_exchange=config.rabbitmq_dlq_exchange,
        max_retries=config.rabbitmq_max_retries,
        retry_ttl_base=config.rabbitmq_retry_ttl_base,
        retry_ttl_multiplier=config.rabbitmq_retry_ttl_multiplier,
        retry_ttl_max=config.rabbitmq_retry_ttl_max,
        permanent_dlq_name=config.rabbitmq_permanent_dlq_name,
    )
    
    # Initialize S3 clients for download (oriane-contents) and upload (oriane-crops)
    s3_download_client = None
    s3_upload_client = None
    
    try:
        # Buckets may be overridden via env/config
        input_bucket = getattr(config, "s3_input_bucket", None) or "oriane-contents"
        output_bucket = getattr(config, "s3_output_bucket", None) or "oriane-crops"

        s3_download_client = S3Client(
            bucket_name=input_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=input_bucket, purpose="downloads")
    except Exception as e:
        logger.critical("Failed to connect to S3", bucket="oriane-contents", error=str(e))
        sys.exit(1)
    
    try:
        s3_upload_client = S3Client(
            bucket_name=output_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
        logger.info("Connected to S3", bucket=output_bucket, purpose="uploads")
    except Exception as e:
        logger.critical("Failed to connect to S3", bucket="oriane-crops", error=str(e))
        sys.exit(1)
    
    if not mq_client.connect():
        logger.critical("Failed to connect to RabbitMQ")
        sys.exit(1)
    
    logger.info("RabbitMQ connected", queue=config.rabbitmq_queue)
    
    # Track processed messages for job lifecycle
    messages_processed = 0
    
    def process_message(message: Any) -> None:
        """Process a single message from the queue."""
        nonlocal messages_processed
        
        # Support both single-dict and batch (list of dicts)
        if isinstance(message, list):
            logger.info(
                "Batch message received",
                batch_size=len(message),
                message_number=messages_processed + 1,
            )
            for item in message:
                try:
                    # Reuse the same handler for a single item
                    process_message(item)
                except Exception as e:
                    # Handle item-level failure without failing the entire batch
                    try:
                        retry_metadata = item.get("_retry_metadata", {}) if isinstance(item, dict) else {}
                        retry_count = retry_metadata.get("retry_count", 0)
                        if config.rabbitmq_enable_dlq:
                            mq_client.send_to_dlq(
                                data=item if isinstance(item, dict) else {"raw": item},
                                failure_reason="Message processing failed",
                                retry_count=retry_count,
                                original_error=str(e),
                            )
                        else:
                            logger.error(
                                "Failed to process item in batch",
                                error=str(e),
                            )
                    except Exception as dlq_err:
                        logger.error("Failed to send batch item to DLQ", error=str(dlq_err))

                # After each item, enforce message limit
                if message_limit and messages_processed >= message_limit:
                    logger.info(
                        "Message limit reached, shutting down",
                        messages_processed=messages_processed,
                        limit=message_limit,
                    )
                    raise KeyboardInterrupt("Message limit reached")
            return

        # If dict wrapper contains a list (e.g., 'items', 'messages', 'records'), treat as batch
        if isinstance(message, dict):
            for wrapper_key in ("items", "messages", "records", "batch"):
                inner = message.get(wrapper_key)
                if isinstance(inner, list):
                    return process_message(inner)

        # Normalize message into a dict if possible
        if isinstance(message, str):
            # Try JSON first; if not JSON, treat as S3 key string
            try:
                parsed = json.loads(message)
                if isinstance(parsed, dict):
                    message = parsed
                elif isinstance(parsed, list):
                    return process_message(parsed)
            except Exception:
                message = {"input_s3_key": message}

        if isinstance(message, dict):
            # Some producers embed payload under 'message' or 'data'
            for embed_key in ("message", "data", "payload"):
                embedded = message.get(embed_key)
                if isinstance(embedded, dict):
                    message = embedded
                    break
                if isinstance(embedded, str):
                    try:
                        parsed = json.loads(embedded)
                        if isinstance(parsed, dict):
                            message = parsed
                            break
                    except Exception:
                        # Not JSON; assume it's an S3 key
                        message = {"input_s3_key": embedded}
                        break

        # Extract aliases
        def first_key(d: Dict[str, Any], keys) -> Optional[Any]:
            for k in keys:
                if k in d:
                    return d[k]
            return None

        if isinstance(message, dict):
            video_id = first_key(message, ["video_id", "videoId", "id", "code"]) or "unknown"
            input_s3_key = first_key(message, [
                "input_s3_key", "s3_input_key", "inputKey", "s3_key", "s3Key", "key", "path", "video_s3_key", "videoKey", "input"
            ])
            job_id = first_key(message, ["job_id", "jobId", "job"]) or None
        else:
            video_id = "unknown"
            input_s3_key = None
            job_id = None
        
        # Optional: Allow override of platform and code from message
        platform_override = message.get("platform")
        code_override = message.get("code")
        
        # Check if this is a retry
        retry_metadata = message.get("_retry_metadata", {}) if isinstance(message, dict) else {}
        retry_count = retry_metadata.get("retry_count", 0)
        
        logger.info(
            "Message received",
            video_id=video_id,
            job_id=job_id,
            retry_count=retry_count,
            message_number=messages_processed + 1
        )
        
        if not input_s3_key:
            # Derive from platform/code if provided by producer (production format)
            if isinstance(message, dict):
                plat_raw = message.get("platform")
                code_raw = message.get("code")
                if plat_raw and code_raw:
                    try:
                        plat, cod = validate_platform_code(str(plat_raw), str(code_raw))
                        input_s3_key = f"{plat}/{cod}/video.mp4"
                        message["input_s3_key"] = input_s3_key
                        if video_id == "unknown":
                            video_id = cod
                        logger.info(
                            "Derived input_s3_key from platform/code",
                            video_id=video_id,
                            platform=plat,
                            code=cod,
                            input_s3_key=input_s3_key,
                        )
                    except Exception as _:
                        # Fall through to error path if validation fails
                        pass
        
        if not input_s3_key:
            logger.error(
                "Invalid message: missing input_s3_key",
                video_id=video_id,
                job_id=job_id
            )
            # Send to DLQ with permanent failure
            if config.rabbitmq_enable_dlq:
                mq_client.send_to_dlq(
                    data=message,
                    failure_reason="Missing required field: input_s3_key",
                    retry_count=config.rabbitmq_max_retries,
                    original_error="Invalid message format"
                )
            messages_processed += 1
            return
        
        local_path = None
        temp_dir = None
        
        try:
             # Parse input S3 key to extract platform and code
            # If overrides are provided in message, use them; otherwise parse from path
            if platform_override and code_override:
                try:
                    platform, code = validate_platform_code(platform_override, code_override)
                    logger.info(
                        "Using platform/code from message",
                        video_id=video_id,
                        platform=platform,
                        code=code
                    )
                except ValueError as e:
                    logger.error(
                        "Invalid platform/code in message",
                        video_id=video_id,
                        platform=platform_override,
                        code=code_override,
                        error=str(e)
                    )
                    raise
            else:
                try:
                    # Accept both legacy <platform>/<code>/video.mp4 and canonical
                    # videos/raw/<platform>/<code>/<code>.mp4
                    s3_key_norm = input_s3_key.strip('/')
                    parts = s3_key_norm.split('/')
                    if len(parts) >= 5 and parts[0] == 'videos' and parts[1] == 'raw':
                        platform, code = validate_platform_code(parts[2], parts[3])
                    else:
                        platform, code = parse_s3_input_path(input_s3_key)
                    logger.info(
                        "Parsed platform/code from S3 path",
                        video_id=video_id,
                        platform=platform,
                        code=code,
                        s3_key=input_s3_key
                    )
                except ValueError as e:
                    logger.error(
                        "Invalid S3 input path format",
                        video_id=video_id,
                        s3_key=input_s3_key,
                        error=str(e)
                    )
                    raise
            
            # Normalize canonical input path and build output S3 key
            # Definitive input location (as requested): <platform>/<code>/video.mp4
            input_download_key = f"{platform}/{code}/video.mp4"
            output_s3_key = build_s3_output_path(platform, code, "video.mp4")
            logger.info(
                "Generated output S3 key",
                video_id=video_id,
                output_key=output_s3_key
            )
            
            # Create temporary directory for this video
            temp_dir = tempfile.mkdtemp(prefix=f"video_{video_id}_", dir=config.tmp_dir)
            temp_path = Path(temp_dir)
            
            # Download from S3 oriane-contents bucket
            local_path = temp_path / f"{video_id}_{Path(input_s3_key).name}"
            
            logger.info(
                "Downloading video from S3",
                video_id=video_id,
                s3_key=input_download_key,
                local_path=str(local_path)
            )
            
            s3_download_client.download_file(
                bucket=input_bucket,
                key=input_download_key,
                local_path=str(local_path)
            )
            
            logger.info("Download completed", video_id=video_id, file_size=local_path.stat().st_size)
            
            # Optionally bypass cropping: directly upload original video
            bypass = os.getenv("ORN_BYPASS_CROP", "").lower() in ("1", "true", "yes")
            if bypass:
                logger.info(
                    "Bypassing crop: uploading original",
                    video_id=video_id,
                    s3_key=output_s3_key,
                )
                # Prefer server-side copy to avoid any local transcode or re-mux
                target_bucket = getattr(s3_upload_client, "bucket_name", None) or output_bucket
                try:
                    # Use server-side copy when source and destination are both S3
                    s3_upload_client.copy_object(
                        src_bucket=input_bucket,
                        src_key=input_download_key,
                        dest_bucket=target_bucket,
                        dest_key=output_s3_key,
                    )
                    # Log object metadata to verify sizes and ETags
                    src_meta = s3_download_client.head_object(input_bucket, input_download_key) or {}
                    dst_meta = s3_upload_client.head_object(target_bucket, output_s3_key) or {}
                    logger.info(
                        "S3 copy metadata",
                        video_id=video_id,
                        src_size=src_meta.get("ContentLength"),
                        src_etag=src_meta.get("ETag"),
                        dst_size=dst_meta.get("ContentLength"),
                        dst_etag=dst_meta.get("ETag"),
                    )
                except Exception:
                    # Fallback: upload local file as-is (no ffmpeg involved)
                    s3_upload_client.upload_file(
                        local_path=str(local_path),
                        bucket=target_bucket,
                        key=output_s3_key,
                    )
                result = {
                    "input": str(local_path),
                    "status": "success",
                    "output": str(local_path),
                    "s3_key": output_s3_key,
                    "error": None,
                }
            else:
                # Process video via cropper
                output_dir = temp_path / "output"
                output_dir.mkdir(parents=True, exist_ok=True)
                
                result = process_single_video(
                    processor,
                    local_path,
                    output_dir,
                    s3_upload_client,
                    upload_key=output_s3_key,
                    logger=logger,
                    video_id=video_id,
                )
            
            # Log result
            if result["status"] == "success" and result["s3_key"]:
                logger.info(
                    "Video processing successful",
                    video_id=video_id,
                    s3_key=result["s3_key"],
                    job_id=job_id
                )
                
                # Prepare message for next stage if needed
                next_message = {
                    "video_id": video_id,
                    "job_id": job_id,
                    "platform": platform,
                    "code": code,
                    "cropped_s3_key": result["s3_key"],
                    "original_s3_key": input_s3_key,
                }
                # TODO: Send to next queue if configured
            else:
                logger.error(
                    "Video processing failed",
                    video_id=video_id,
                    error=result.get("error"),
                    job_id=job_id
                )
                raise Exception(result.get("error", "Unknown processing error"))
                
        except Exception as e:
            error_msg = str(e)
            error_trace = traceback.format_exc()
            logger.error(
                "Failed to process message",
                video_id=video_id,
                job_id=job_id,
                error=error_msg,
                traceback=error_trace
            )
            # Re-raise to trigger DLQ handling
            raise
        finally:
            # Cleanup temporary files
            if local_path and local_path.exists():
                try:
                    local_path.unlink()
                    logger.debug("Cleaned up input file", video_id=video_id, file=str(local_path))
                except Exception as e:
                    logger.warning("Failed to cleanup input file", video_id=video_id, error=str(e))
            
            # Cleanup temporary directory
            if temp_dir and Path(temp_dir).exists():
                try:
                    import shutil
                    shutil.rmtree(temp_dir)
                    logger.debug("Cleaned up temp directory", video_id=video_id, dir=temp_dir)
                except Exception as e:
                    logger.warning("Failed to cleanup temp directory", video_id=video_id, error=str(e))
            
            messages_processed += 1
            
            # Check if we've reached the message limit
            if message_limit and messages_processed >= message_limit:
                logger.info(
                    "Message limit reached, shutting down",
                    messages_processed=messages_processed,
                    limit=message_limit
                )
                # Signal to stop consuming
                raise KeyboardInterrupt("Message limit reached")
    
    try:
        logger.info("Starting message consumption", queue=config.rabbitmq_queue)
        mq_client.consume_messages(process_message)
    except KeyboardInterrupt as e:
        if "Message limit reached" in str(e):
            logger.info("Job completed successfully", messages_processed=messages_processed)
        else:
            logger.info("Service interrupted", messages_processed=messages_processed)
    except Exception as e:
        logger.error("Service error", error=str(e), traceback=traceback.format_exc())
        raise
    finally:
        logger.info("Closing connections", messages_processed=messages_processed)
        mq_client.close()


def main() -> None:
    """Main entry point for video cropper service."""
    parser = argparse.ArgumentParser(
        description="Video Cropper ETL Service - Processes videos from message queue"
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Path to .env configuration file",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )
    parser.add_argument(
        "--message-limit",
        type=int,
        help="Maximum number of messages to process before exiting (for job-based lifecycle)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{PLATFORM_ID}/{SERVICE_ID} v{SERVICE_VERSION}",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging(args.log_level)
    logger = StructuredLogger("main")
    
    logger.info(
        "Starting video cropper service",
        config_file=str(args.config) if args.config else "default",
        message_limit=args.message_limit
    )
    
    try:
        # Load configuration
        config = ServiceConfig.from_env(args.config)
        config.validate()
        
        # Run service mode
        service_mode(config, message_limit=args.message_limit)
        
    except ValueError as e:
        logger.critical("Configuration error", error=str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("Service interrupted by user")
        sys.exit(0)
    except Exception as e:
        logger.critical("Service failed", error=str(e), traceback=traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
