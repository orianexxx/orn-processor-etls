"""service.py – Video Cropper ETL orchestration (no src/ dependencies).

Wires config, shared utilities, and the reusable processor from `processors/`.
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

# Import _shared modules using importlib to avoid path conflicts
_src_dir = Path(__file__).parent  # src/
_service_dir = _src_dir.parent  # 01_video-cropper/
_acquisition_dir = _service_dir.parent  # acquisition/
_py_dir = _acquisition_dir.parent  # etls/python/
_shared_dir = _py_dir / "_shared"  # etls/python/_shared/

import importlib.util


# Import all required modules
def _import_shared_module(module_path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, _shared_dir / module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Import the new video-cropper processor package
# Need to add the processor directory to sys.path for relative imports to work
import sys

_processor_src_dir = _shared_dir / "processors" / "video-cropper" / "src"
if str(_processor_src_dir) not in sys.path:
    sys.path.insert(0, str(_processor_src_dir))

# Import the processor classes directly
from processor import VideoCropper, CropResult

# Import VideoCropperConfig with explicit path to avoid conflict with local config
_processor_config_spec = importlib.util.spec_from_file_location(
    "processor_config",
    _shared_dir / "processors" / "video-cropper" / "src" / "config.py",
)
_processor_config = importlib.util.module_from_spec(_processor_config_spec)
_processor_config_spec.loader.exec_module(_processor_config)
VideoCropperConfig = _processor_config.VideoCropperConfig
_rabbitmq_client = _import_shared_module(
    "clients/rabbitmq_client.py", "rabbitmq_client"
)
_s3_client = _import_shared_module("clients/s3_client.py", "s3_client")
_message_parser = _import_shared_module("handlers/message_parser.py", "message_parser")
_health_server = _import_shared_module("services/health_server.py", "health_server")
_s3_paths = _import_shared_module("utils/s3_paths.py", "s3_paths")
_s3_transfer = _import_shared_module("utils/s3_transfer.py", "s3_transfer")
_shared_logging = _import_shared_module("logging.py", "shared_logging")
_error_handler = _import_shared_module("handlers/error_handler.py", "error_handler")

# Import ServiceConfig using importlib to avoid path conflicts
_config_spec = importlib.util.spec_from_file_location(
    "service_config", _service_dir / "config" / "config.py"
)
_service_config = importlib.util.module_from_spec(_config_spec)
_config_spec.loader.exec_module(_service_config)

ServiceConfig = _service_config.ServiceConfig

# Classes imported directly above
create_mq_client = _rabbitmq_client.create_client
S3Client = _s3_client.S3Client
MessageParser = _message_parser.MessageParser
MessageValidationError = _message_parser.MessageValidationError
HealthCheckServer = _health_server.HealthCheckServer
validate_platform_code = _s3_paths.validate_platform_code
build_s3_output_path = _s3_paths.build_s3_output_path
S3TransferManager = _s3_transfer.S3TransferManager
S3OperationError = _s3_transfer.S3OperationError
StructuredLogger = _shared_logging.StructuredLogger

# Import shared error handling
ErrorHandler = _error_handler.ErrorHandler
ErrorClassifier = _error_handler.ErrorClassifier


PLATFORM_ID = "oriane"
SERVICE_ID = "video-cropper"
SERVICE_VERSION = "1.0.0"


class ServiceStructuredLogger(StructuredLogger):
    def __init__(self, name: str):
        super().__init__(
            name, platform=PLATFORM_ID, service=SERVICE_ID, version=SERVICE_VERSION
        )


def _build_s3_clients(config: ServiceConfig) -> tuple[S3Client, S3Client]:
    logger = ServiceStructuredLogger("s3-client-factory")
    input_bucket = getattr(config, "s3_input_bucket", None) or "oriane-contents"
    output_bucket = getattr(config, "s3_output_bucket", None) or "oriane-crops"

    # Check if we should use mock S3 for testing
    use_mock_s3 = os.getenv("USE_MOCK_S3", "false").lower() in ("true", "1", "yes")

    if use_mock_s3:
        MockS3Client = _s3_client.MockS3Client
        logger.info("Using mock S3 clients for testing")
        s3_download = MockS3Client(bucket_name=input_bucket)
        s3_upload = MockS3Client(bucket_name=output_bucket)
    else:
        s3_download = S3Client(
            bucket_name=input_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )

        s3_upload = S3Client(
            bucket_name=output_bucket,
            region=config.s3_region,
            endpoint_url=getattr(config, "s3_endpoint_url", None),
            access_key=getattr(config, "aws_access_key_id", None),
            secret_key=getattr(config, "aws_secret_access_key", None),
        )
    return s3_download, s3_upload


def _candidate_input_keys(platform: str, code: str) -> list[str]:
    # Keep compatibility with existing layout: default + canonical
    return [
        f"{platform}/{code}/video.mp4",
        f"videos/raw/{platform}/{code}/{code}.mp4",
    ]


def service_mode(config: ServiceConfig, message_limit: Optional[int] = None) -> None:
    logger = ServiceStructuredLogger("video-cropper")
    logger.info("Initializing service", message_limit=message_limit)

    # Initialize shared components
    error_handler = ErrorHandler()

    # Initialize circuit breakers for external services
    s3_circuit_breaker = {
        "failures": 0,
        "last_failure": 0,
        "threshold": 5,
        "timeout": 60,
    }
    rabbitmq_circuit_breaker = {
        "failures": 0,
        "last_failure": 0,
        "threshold": 3,
        "timeout": 30,
    }

    # Simple metrics tracking (can be enhanced later with proper metrics system)
    metrics = {
        "messages_received": 0,
        "messages_processed": 0,
        "messages_failed": 0,
        "videos_processed": 0,
        "videos_bypassed": 0,
        "errors_by_type": {},
    }

    def record_metric(metric_name: str, increment: int = 1):
        metrics[metric_name] = metrics.get(metric_name, 0) + increment

    def record_error_type(error_type: str):
        metrics["errors_by_type"][error_type] = (
            metrics["errors_by_type"].get(error_type, 0) + 1
        )

    def check_circuit_breaker(circuit_breaker: dict, service_name: str) -> bool:
        """Check if circuit breaker allows operation."""
        current_time = time.time()

        # Reset if timeout period has passed
        if (current_time - circuit_breaker["last_failure"]) > circuit_breaker[
            "timeout"
        ]:
            circuit_breaker["failures"] = 0

        # Check if circuit is open
        if circuit_breaker["failures"] >= circuit_breaker["threshold"]:
            logger.warning(f"Circuit breaker OPEN for {service_name}")
            return False

        return True

    def record_circuit_breaker_success(circuit_breaker: dict):
        """Record successful operation."""
        circuit_breaker["failures"] = 0

    def record_circuit_breaker_failure(circuit_breaker: dict):
        """Record failed operation."""
        circuit_breaker["failures"] += 1
        circuit_breaker["last_failure"] = time.time()

    # Initialize video cropper processor with proper config
    processor_config = VideoCropperConfig(tmp_dir=config.tmp_dir)
    processor = VideoCropper(processor_config)
    if not processor.is_available():
        logger.critical("ffmpeg not available")
        sys.exit(1)

    # Health server with metrics endpoint
    health_server = HealthCheckServer(port=8080)

    # Add custom metrics endpoint to health server
    def get_metrics():
        return {
            "service": SERVICE_ID,
            "version": SERVICE_VERSION,
            "platform": PLATFORM_ID,
            "metrics": metrics,
            "messages_processed_total": messages_processed,
        }

    # If health server supports custom endpoints, add metrics
    if hasattr(health_server, "add_endpoint"):
        health_server.add_endpoint("/metrics", get_metrics)

    health_server.start()
    health_server.set_ready(True)

    # MQ clients
    mq_client = create_mq_client(
        host=config.rabbitmq_host,
        protocol=getattr(config, "rabbitmq_protocol", None),
        virtual_host=getattr(config, "rabbitmq_vhost", "/"),
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=config.rabbitmq_queue_name,
        dlq_exchange_name=config.rabbitmq_dlq_exchange_name,
        max_retries=config.rabbitmq_max_retries,
        retry_ttl_base=config.rabbitmq_retry_ttl_base,
        retry_ttl_multiplier=config.rabbitmq_retry_ttl_multiplier,
        retry_ttl_max=config.rabbitmq_retry_ttl_max,
    )

    next_queue_name = getattr(config, "rabbitmq_next_queue", "video-to-frames")
    mq_next_client = create_mq_client(
        host=config.rabbitmq_host,
        protocol=getattr(config, "rabbitmq_protocol", None),
        virtual_host=getattr(config, "rabbitmq_vhost", "/"),
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=next_queue_name,
        enable_dlq=False,
    )

    # S3
    s3_download, s3_upload = _build_s3_clients(config)

    # Configure connection pooling for better performance
    for client in [s3_download, s3_upload]:
        if hasattr(client, "client") and hasattr(client.client.meta, "config"):
            client.client.meta.config.max_pool_connections = 50

    s3_transfer = S3TransferManager(s3_download, s3_upload)

    if not mq_client.connect():
        logger.critical("Failed to connect to RabbitMQ")
        sys.exit(1)
    if not mq_next_client.connect():
        logger.critical(
            "Failed to connect producer to next queue", next_queue=next_queue_name
        )
        sys.exit(1)
    logger.info(
        "RabbitMQ connected",
        queue=config.rabbitmq_queue_name,
        next_queue=next_queue_name,
    )

    parser = MessageParser()
    messages_processed = 0

    def process_single_message_item(message_item: Dict[str, Any]) -> None:
        nonlocal messages_processed
        start_time = time.time()
        video_id = "unknown"
        platform = "unknown"

        # Generate trace ID for distributed tracing
        import uuid

        trace_id = str(uuid.uuid4())[:8]

        try:
            parsed = parser.parse_message(message_item)
            video_id, job_id, platform_raw, code_raw = parser.extract_message_fields(
                parsed
            )

            retry_metadata = parsed.get("_retry_metadata", {})
            retry_count = retry_metadata.get("retry_count", 0)

            logger.info(
                "Message received",
                video_id=video_id,
                job_id=job_id,
                retry_count=retry_count,
                message_number=messages_processed + 1,
                trace_id=trace_id,
            )

            # Record message received
            record_metric("messages_received")

            # Validate and normalize platform/code
            platform, code = validate_platform_code(platform_raw, code_raw)
            if video_id == "unknown":
                video_id = code

            # Prepare temp workspace
            tmp_dir = Path(config.tmp_dir)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            local_dir = tmp_dir / f"video_{video_id}"
            local_dir.mkdir(parents=True, exist_ok=True)
            local_path = local_dir / f"{video_id}_video.mp4"
            output_dir = local_dir / "output"
            output_dir.mkdir(parents=True, exist_ok=True)

            # Download input from S3 (first matching key)
            input_key = s3_transfer.try_download_first(
                _candidate_input_keys(platform, code),
                local_path=local_path,
                input_bucket=getattr(config, "s3_input_bucket", None),
            )

            # Bypass mode support via env flag
            bypass = os.getenv("ORN_BYPASS_CROP", "").lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
            output_key = build_s3_output_path(platform, code, "video.mp4")

            # Process video with performance monitoring
            process_start_time = time.time()
            if bypass:
                logger.info(
                    "Bypassing crop processing", video_id=video_id, trace_id=trace_id
                )
                s3_transfer.copy_object(
                    input_key,
                    output_key,
                    input_bucket=getattr(config, "s3_input_bucket", None),
                    output_bucket=getattr(config, "s3_output_bucket", None),
                )
                record_metric("videos_bypassed")
            else:
                logger.info(
                    "Starting crop processing", video_id=video_id, trace_id=trace_id
                )
                # Use the new crop_video method that returns CropResult
                crop_result = processor.crop_video(
                    local_path, output_dir / local_path.name
                )

                logger.info(
                    "Crop processing completed",
                    video_id=video_id,
                    was_cropped=crop_result.was_cropped,
                    crop_rect=crop_result.crop_rect,
                    trace_id=trace_id,
                )

                s3_transfer.upload(
                    crop_result.output_path,
                    output_key,
                    output_bucket=getattr(config, "s3_output_bucket", None),
                )
                record_metric("videos_processed")

            # Record processing performance
            processing_duration = time.time() - process_start_time
            metrics["processing_times"] = metrics.get("processing_times", [])
            metrics["processing_times"].append(processing_duration)
            if len(metrics["processing_times"]) > 100:  # Keep last 100 times
                metrics["processing_times"] = metrics["processing_times"][-100:]

            # Publish next-stage message
            next_message = {
                "video_id": video_id,
                "job_id": job_id,
                "platform": platform,
                "code": code,
                "cropped_s3_key": output_key,
            }
            sent = mq_next_client.send_message(
                config.rabbitmq_next_queue_exchange_name,
                config.rabbitmq_next_queue_exchange_routing_key,
                next_message,
            )
            if sent:
                logger.info(
                    "Next-stage message published",
                    next_queue=next_queue_name,
                    video_id=video_id,
                )
            else:
                logger.error(
                    "Failed to publish next-stage message",
                    next_queue=next_queue_name,
                    video_id=video_id,
                )
                record_metric("publish_failures")

            # Record successful processing
            record_metric("messages_processed")

        except MessageValidationError as e:
            # Use shared error handler for classification
            error_type, severity = ErrorClassifier.classify(e)
            logger.error(
                "Invalid message format",
                error=str(e),
                message=str(message_item)[:200],
                error_type=error_type.value,
                severity=severity.name,
            )

            record_metric("messages_failed")
            record_error_type("validation_error")

            if config.rabbitmq_enable_dlq:
                mq_client.send_to_dlq(
                    data=message_item,
                    failure_reason="Invalid message format",
                    retry_count=config.rabbitmq_max_retries,
                    original_error=str(e),
                )

        except (S3OperationError, ValueError) as e:
            # Use shared error handler
            error_type, severity = ErrorClassifier.classify(e)
            logger.error(
                "Processing operation failed",
                error=str(e),
                error_type=error_type.value,
                severity=severity.name,
                video_id=video_id,
            )

            record_metric("messages_failed")
            record_error_type(error_type.value)

            # Most S3/processing errors should go to DLQ
            if config.rabbitmq_enable_dlq:
                retry_metadata = (
                    message_item.get("_retry_metadata", {})
                    if isinstance(message_item, dict)
                    else {}
                )
                retry_count = retry_metadata.get("retry_count", 0)
                mq_client.send_to_dlq(
                    data=(
                        message_item
                        if isinstance(message_item, dict)
                        else {"raw": message_item}
                    ),
                    failure_reason="Processing operation failed",
                    retry_count=retry_count,
                    original_error=str(e),
                )

        except Exception as e:
            # Catch-all for unexpected errors
            error_type, severity = ErrorClassifier.classify(e)
            logger.error(
                "Unexpected error during message processing",
                error=str(e),
                traceback=traceback.format_exc(),
                error_type=error_type.value,
                severity=severity.name,
                video_id=video_id,
            )

            record_metric("messages_failed")
            record_error_type("unexpected_error")
            raise
        finally:
            # Enforce message limit at item granularity
            messages_processed += 1
            if message_limit and messages_processed >= message_limit:
                logger.info(
                    "Message limit reached, shutting down",
                    messages_processed=messages_processed,
                    limit=message_limit,
                )
                raise KeyboardInterrupt("Message limit reached")

    def process_message(message: Any) -> None:
        # Batch support: unwrap dict-wrapped lists and flat lists
        if isinstance(message, list):
            for item in message:
                try:
                    process_single_message_item(item)
                except (MessageValidationError, S3OperationError, ValueError) as e:
                    # DLQ already handled inside; continue to next item
                    logger.error("Failed to process item in batch", error=str(e))
                except Exception as e:
                    # Unexpected error in batch item
                    logger.error(
                        "Unexpected error processing batch item",
                        error=str(e),
                        traceback=traceback.format_exc(),
                    )
            return
        if isinstance(message, dict):
            for wrapper_key in ("items", "messages", "records", "batch"):
                inner = message.get(wrapper_key)
                if isinstance(inner, list):
                    return process_message(inner)
        process_single_message_item(message)

    try:
        logger.info("Starting message consumption", queue=config.rabbitmq_queue_name)
        mq_client.consume_messages(process_message, exit_on_idle=True)
    except KeyboardInterrupt as e:
        if "Message limit reached" in str(e):
            logger.info(
                "Job completed successfully", messages_processed=messages_processed
            )
        else:
            logger.info("Service interrupted", messages_processed=messages_processed)
    except Exception as e:
        logger.error("Service error", error=str(e), traceback=traceback.format_exc())
        raise
    finally:
        logger.info("Closing connections", messages_processed=messages_processed)
        mq_client.close()
        try:
            mq_next_client.close()
        except (ConnectionError, OSError) as e:
            logger.warning("Error closing next queue client", error=str(e))
        try:
            health_server.stop()
        except (ConnectionError, OSError) as e:
            logger.warning("Error stopping health server", error=str(e))
