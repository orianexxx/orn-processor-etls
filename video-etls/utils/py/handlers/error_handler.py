#!/usr/bin/env python3
"""
Error handler module for video cropper service.
Provides error classification, retry logic, cleanup routines, and alerting.
"""

import os
import sys
import json
import time
import logging
import traceback
import shutil
from enum import Enum
from typing import Dict, Any, Optional, List, Tuple, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import boto3
from botocore.exceptions import ClientError, ConnectionError as BotoConnectionError

# Configure logging
logger = logging.getLogger(__name__)


class ErrorType(Enum):
    """Classification of error types."""
    TRANSIENT_NETWORK = "transient_network"
    TRANSIENT_RESOURCE = "transient_resource"
    TRANSIENT_THROTTLE = "transient_throttle"
    PERMANENT_AUTH = "permanent_auth"
    PERMANENT_CONFIG = "permanent_config"
    PERMANENT_DATA = "permanent_data"
    PERMANENT_LOGIC = "permanent_logic"
    UNKNOWN = "unknown"


class ErrorSeverity(Enum):
    """Error severity levels."""
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class ErrorContext:
    """Context information for an error."""
    error_type: ErrorType
    severity: ErrorSeverity
    message: str
    exception: Optional[Exception] = None
    traceback: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)
    video_id: Optional[str] = None
    s3_bucket: Optional[str] = None
    s3_key: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    additional_data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetryPolicy:
    """Retry policy configuration."""
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True


class ErrorClassifier:
    """Classifies errors into transient or permanent categories."""
    
    # S3 error mappings
    S3_TRANSIENT_ERRORS = {
        'ServiceUnavailable': ErrorType.TRANSIENT_NETWORK,
        'RequestTimeout': ErrorType.TRANSIENT_NETWORK,
        'RequestTimeoutException': ErrorType.TRANSIENT_NETWORK,
        'ThrottlingException': ErrorType.TRANSIENT_THROTTLE,
        'TooManyRequestsException': ErrorType.TRANSIENT_THROTTLE,
        'ProvisionedThroughputExceededException': ErrorType.TRANSIENT_THROTTLE,
        'SlowDown': ErrorType.TRANSIENT_THROTTLE,
        'BandwidthLimitExceeded': ErrorType.TRANSIENT_THROTTLE,
        'ConnectionError': ErrorType.TRANSIENT_NETWORK,
        'EndpointConnectionError': ErrorType.TRANSIENT_NETWORK,
        'IncompleteRead': ErrorType.TRANSIENT_NETWORK,
    }
    
    S3_PERMANENT_ERRORS = {
        'NoSuchBucket': ErrorType.PERMANENT_CONFIG,
        'NoSuchKey': ErrorType.PERMANENT_DATA,
        'AccessDenied': ErrorType.PERMANENT_AUTH,
        'Forbidden': ErrorType.PERMANENT_AUTH,
        'InvalidAccessKeyId': ErrorType.PERMANENT_AUTH,
        'SignatureDoesNotMatch': ErrorType.PERMANENT_AUTH,
        'TokenRefreshError': ErrorType.PERMANENT_AUTH,
        'InvalidBucketName': ErrorType.PERMANENT_CONFIG,
        'InvalidObjectState': ErrorType.PERMANENT_DATA,
        'NoSuchUpload': ErrorType.PERMANENT_DATA,
    }
    
    @classmethod
    def classify(cls, exception: Exception) -> Tuple[ErrorType, ErrorSeverity]:
        """
        Classify an exception into error type and severity.
        
        Args:
            exception: The exception to classify
            
        Returns:
            Tuple of (ErrorType, ErrorSeverity)
        """
        error_type = ErrorType.UNKNOWN
        severity = ErrorSeverity.MEDIUM
        
        # Handle S3/Boto3 errors
        if isinstance(exception, ClientError):
            error_code = exception.response.get('Error', {}).get('Code', '')
            
            if error_code in cls.S3_TRANSIENT_ERRORS:
                error_type = cls.S3_TRANSIENT_ERRORS[error_code]
                severity = ErrorSeverity.LOW if error_type == ErrorType.TRANSIENT_THROTTLE else ErrorSeverity.MEDIUM
            elif error_code in cls.S3_PERMANENT_ERRORS:
                error_type = cls.S3_PERMANENT_ERRORS[error_code]
                severity = ErrorSeverity.HIGH if error_type == ErrorType.PERMANENT_AUTH else ErrorSeverity.CRITICAL
            else:
                logger.warning(f"Unknown S3 error code: {error_code}")
                error_type = ErrorType.UNKNOWN
                severity = ErrorSeverity.HIGH
        
        # Handle connection errors
        elif isinstance(exception, (ConnectionError, BotoConnectionError, TimeoutError)):
            error_type = ErrorType.TRANSIENT_NETWORK
            severity = ErrorSeverity.MEDIUM
        
        # Handle file system errors
        elif isinstance(exception, (IOError, OSError)):
            if "No space left" in str(exception):
                error_type = ErrorType.TRANSIENT_RESOURCE
                severity = ErrorSeverity.HIGH
            elif "Permission denied" in str(exception):
                error_type = ErrorType.PERMANENT_CONFIG
                severity = ErrorSeverity.CRITICAL
            else:
                error_type = ErrorType.TRANSIENT_RESOURCE
                severity = ErrorSeverity.MEDIUM
        
        # Handle memory errors
        elif isinstance(exception, MemoryError):
            error_type = ErrorType.TRANSIENT_RESOURCE
            severity = ErrorSeverity.HIGH
        
        # Handle configuration errors
        elif isinstance(exception, (ValueError, TypeError, AttributeError)):
            error_type = ErrorType.PERMANENT_CONFIG
            severity = ErrorSeverity.CRITICAL
        
        # Handle logic errors
        elif isinstance(exception, (AssertionError, NotImplementedError)):
            error_type = ErrorType.PERMANENT_LOGIC
            severity = ErrorSeverity.CRITICAL
        
        return error_type, severity


class RetryManager:
    """Manages retry logic based on error classification."""
    
    def __init__(self, default_policy: Optional[RetryPolicy] = None):
        """
        Initialize retry manager.
        
        Args:
            default_policy: Default retry policy to use
        """
        self.default_policy = default_policy or RetryPolicy()
        self.error_policies = self._init_error_policies()
    
    def _init_error_policies(self) -> Dict[ErrorType, RetryPolicy]:
        """Initialize specific retry policies for different error types."""
        return {
            ErrorType.TRANSIENT_NETWORK: RetryPolicy(
                max_attempts=5,
                base_delay=2.0,
                max_delay=60.0
            ),
            ErrorType.TRANSIENT_RESOURCE: RetryPolicy(
                max_attempts=3,
                base_delay=5.0,
                max_delay=30.0
            ),
            ErrorType.TRANSIENT_THROTTLE: RetryPolicy(
                max_attempts=10,
                base_delay=1.0,
                max_delay=120.0,
                exponential_base=1.5
            ),
            ErrorType.PERMANENT_AUTH: RetryPolicy(max_attempts=1),
            ErrorType.PERMANENT_CONFIG: RetryPolicy(max_attempts=1),
            ErrorType.PERMANENT_DATA: RetryPolicy(max_attempts=1),
            ErrorType.PERMANENT_LOGIC: RetryPolicy(max_attempts=1),
            ErrorType.UNKNOWN: RetryPolicy(max_attempts=2, base_delay=5.0)
        }
    
    def should_retry(self, context: ErrorContext) -> bool:
        """
        Determine if an operation should be retried.
        
        Args:
            context: Error context
            
        Returns:
            True if should retry, False otherwise
        """
        policy = self.error_policies.get(context.error_type, self.default_policy)
        return context.retry_count < policy.max_attempts
    
    def calculate_delay(self, context: ErrorContext) -> float:
        """
        Calculate retry delay based on error type and retry count.
        
        Args:
            context: Error context
            
        Returns:
            Delay in seconds
        """
        policy = self.error_policies.get(context.error_type, self.default_policy)
        
        # Calculate exponential backoff
        delay = min(
            policy.base_delay * (policy.exponential_base ** context.retry_count),
            policy.max_delay
        )
        
        # Add jitter if enabled
        if policy.jitter:
            import random
            delay *= (0.5 + random.random())
        
        return delay
    
    def execute_with_retry(
        self,
        func: Callable,
        args: tuple = (),
        kwargs: dict = None,
        context: Optional[ErrorContext] = None
    ) -> Any:
        """
        Execute a function with retry logic.
        
        Args:
            func: Function to execute
            args: Positional arguments for function
            kwargs: Keyword arguments for function
            context: Initial error context
            
        Returns:
            Function result
            
        Raises:
            Exception: If all retries are exhausted
        """
        kwargs = kwargs or {}
        context = context or ErrorContext(
            error_type=ErrorType.UNKNOWN,
            severity=ErrorSeverity.MEDIUM,
            message="Retry execution"
        )
        
        last_exception = None
        
        while True:
            try:
                return func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                error_type, severity = ErrorClassifier.classify(e)
                
                context.error_type = error_type
                context.severity = severity
                context.exception = e
                context.traceback = traceback.format_exc()
                context.retry_count += 1
                
                if not self.should_retry(context):
                    logger.error(f"Max retries exceeded for {func.__name__}: {str(e)}")
                    raise
                
                delay = self.calculate_delay(context)
                logger.warning(
                    f"Retry {context.retry_count}/{context.max_retries} "
                    f"for {func.__name__} after {delay:.2f}s delay. "
                    f"Error: {str(e)}"
                )
                time.sleep(delay)


class ErrorReporter:
    """Handles error reporting and logging."""
    
    def __init__(self, log_dir: Optional[str] = None, enable_alerts: bool = True):
        """
        Initialize error reporter.
        
        Args:
            log_dir: Directory for error logs
            enable_alerts: Enable alert notifications
        """
        self.log_dir = log_dir or "/tmp/video_cropper_errors"
        self.enable_alerts = enable_alerts
        os.makedirs(self.log_dir, exist_ok=True)
        
        # Initialize alert handlers
        self.alert_handlers = []
        if enable_alerts:
            self._init_alert_handlers()
    
    def _init_alert_handlers(self):
        """Initialize alert handlers (SNS, email, etc.)."""
        # SNS alerting
        if os.getenv('AWS_SNS_TOPIC_ARN'):
            self.alert_handlers.append(self._send_sns_alert)
        
        # CloudWatch alerting
        if os.getenv('ENABLE_CLOUDWATCH_ALERTS', 'false').lower() == 'true':
            self.alert_handlers.append(self._send_cloudwatch_alert)
    
    def report(self, context: ErrorContext):
        """
        Report an error with full context.
        
        Args:
            context: Error context
        """
        # Log to file
        self._log_to_file(context)
        
        # Log to standard logger
        self._log_to_logger(context)
        
        # Send alerts for critical errors
        if context.severity in [ErrorSeverity.HIGH, ErrorSeverity.CRITICAL]:
            self._send_alerts(context)
        
        # Update metrics
        self._update_metrics(context)
    
    def _log_to_file(self, context: ErrorContext):
        """Log error to file with full context."""
        error_file = os.path.join(
            self.log_dir,
            f"error_{context.timestamp.strftime('%Y%m%d_%H%M%S')}_{context.video_id or 'unknown'}.json"
        )
        
        error_data = {
            'timestamp': context.timestamp.isoformat(),
            'error_type': context.error_type.value,
            'severity': context.severity.name,
            'message': context.message,
            'video_id': context.video_id,
            's3_bucket': context.s3_bucket,
            's3_key': context.s3_key,
            'retry_count': context.retry_count,
            'exception': str(context.exception) if context.exception else None,
            'traceback': context.traceback,
            'additional_data': context.additional_data
        }
        
        try:
            with open(error_file, 'w') as f:
                json.dump(error_data, f, indent=2, default=str)
            logger.debug(f"Error logged to {error_file}")
        except Exception as e:
            logger.error(f"Failed to write error log file: {e}")
    
    def _log_to_logger(self, context: ErrorContext):
        """Log error using standard logger."""
        log_message = (
            f"Error processing video {context.video_id or 'unknown'}: "
            f"{context.message} "
            f"[Type: {context.error_type.value}, Severity: {context.severity.name}]"
        )
        
        if context.severity == ErrorSeverity.CRITICAL:
            logger.critical(log_message)
        elif context.severity == ErrorSeverity.HIGH:
            logger.error(log_message)
        elif context.severity == ErrorSeverity.MEDIUM:
            logger.warning(log_message)
        else:
            logger.info(log_message)
        
        if context.traceback:
            logger.debug(f"Traceback:\n{context.traceback}")
    
    def _send_alerts(self, context: ErrorContext):
        """Send alerts for critical errors."""
        if not self.enable_alerts:
            return
        
        for handler in self.alert_handlers:
            try:
                handler(context)
            except Exception as e:
                logger.error(f"Failed to send alert: {e}")
    
    def _send_sns_alert(self, context: ErrorContext):
        """Send SNS alert for critical errors."""
        topic_arn = os.getenv('AWS_SNS_TOPIC_ARN')
        if not topic_arn:
            return
        
        try:
            sns = boto3.client('sns')
            
            message = {
                'default': f"Critical error in video cropper: {context.message}",
                'email': self._format_email_alert(context),
                'sms': f"ALERT: Video cropper error - {context.error_type.value}"
            }
            
            sns.publish(
                TopicArn=topic_arn,
                Message=json.dumps(message),
                MessageStructure='json',
                Subject=f"Video Cropper Alert - {context.severity.name}"
            )
            
            logger.info(f"SNS alert sent for error: {context.message}")
        except Exception as e:
            logger.error(f"Failed to send SNS alert: {e}")
    
    def _send_cloudwatch_alert(self, context: ErrorContext):
        """Send CloudWatch metric for monitoring."""
        try:
            cloudwatch = boto3.client('cloudwatch')
            
            cloudwatch.put_metric_data(
                Namespace='VideoCropper',
                MetricData=[
                    {
                        'MetricName': 'ErrorCount',
                        'Value': 1,
                        'Unit': 'Count',
                        'Dimensions': [
                            {'Name': 'ErrorType', 'Value': context.error_type.value},
                            {'Name': 'Severity', 'Value': context.severity.name}
                        ],
                        'Timestamp': context.timestamp
                    }
                ]
            )
            
            logger.debug("CloudWatch metric sent")
        except Exception as e:
            logger.error(f"Failed to send CloudWatch metric: {e}")
    
    def _format_email_alert(self, context: ErrorContext) -> str:
        """Format error context for email alert."""
        return f"""
Video Cropper Error Alert
========================

Timestamp: {context.timestamp.isoformat()}
Severity: {context.severity.name}
Error Type: {context.error_type.value}

Video ID: {context.video_id or 'N/A'}
S3 Bucket: {context.s3_bucket or 'N/A'}
S3 Key: {context.s3_key or 'N/A'}

Message: {context.message}

Retry Count: {context.retry_count}/{context.max_retries}

Exception: {str(context.exception) if context.exception else 'N/A'}

Additional Data:
{json.dumps(context.additional_data, indent=2, default=str)}

Please investigate immediately if this is a critical error.
"""
    
    def _update_metrics(self, context: ErrorContext):
        """Update internal metrics for monitoring."""
        # This could be extended to update a metrics database or service
        metrics_file = os.path.join(self.log_dir, "error_metrics.json")
        
        try:
            # Load existing metrics
            if os.path.exists(metrics_file):
                with open(metrics_file, 'r') as f:
                    metrics = json.load(f)
            else:
                metrics = {
                    'total_errors': 0,
                    'errors_by_type': {},
                    'errors_by_severity': {},
                    'last_error': None
                }
            
            # Update metrics
            metrics['total_errors'] += 1
            metrics['errors_by_type'][context.error_type.value] = \
                metrics['errors_by_type'].get(context.error_type.value, 0) + 1
            metrics['errors_by_severity'][context.severity.name] = \
                metrics['errors_by_severity'].get(context.severity.name, 0) + 1
            metrics['last_error'] = context.timestamp.isoformat()
            
            # Save metrics
            with open(metrics_file, 'w') as f:
                json.dump(metrics, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to update metrics: {e}")


class CleanupManager:
    """Manages cleanup operations for failed processing."""
    
    def __init__(self, temp_dir: str = "/tmp/video_cropper"):
        """
        Initialize cleanup manager.
        
        Args:
            temp_dir: Temporary directory for processing
        """
        self.temp_dir = temp_dir
        self.s3_client = None
        self._init_s3_client()
    
    def _init_s3_client(self):
        """Initialize S3 client if AWS credentials are available."""
        try:
            self.s3_client = boto3.client('s3')
        except Exception as e:
            logger.warning(f"Failed to initialize S3 client: {e}")
    
    def cleanup_failed_processing(
        self,
        context: ErrorContext,
        video_path: Optional[str] = None,
        temp_files: Optional[List[str]] = None
    ):
        """
        Clean up resources after failed processing.
        
        Args:
            context: Error context
            video_path: Path to video file
            temp_files: List of temporary files to clean
        """
        logger.info(f"Starting cleanup for failed processing of {context.video_id}")
        
        # Clean local files
        self._cleanup_local_files(video_path, temp_files)
        
        # Clean S3 partial uploads
        if context.s3_bucket and context.s3_key:
            self._cleanup_s3_partial_uploads(context.s3_bucket, context.s3_key)
        
        # Clean temporary directory
        self._cleanup_temp_directory(context.video_id)
        
        # Release any locks or resources
        self._release_resources(context)
        
        logger.info(f"Cleanup completed for {context.video_id}")
    
    def _cleanup_local_files(
        self,
        video_path: Optional[str] = None,
        temp_files: Optional[List[str]] = None
    ):
        """Clean up local temporary files."""
        files_to_clean = temp_files or []
        
        if video_path and os.path.exists(video_path):
            files_to_clean.append(video_path)
        
        for file_path in files_to_clean:
            try:
                if os.path.exists(file_path):
                    if os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                        logger.debug(f"Removed directory: {file_path}")
                    else:
                        os.remove(file_path)
                        logger.debug(f"Removed file: {file_path}")
            except Exception as e:
                logger.error(f"Failed to remove {file_path}: {e}")
    
    def _cleanup_s3_partial_uploads(self, bucket: str, key: str):
        """Clean up partial S3 uploads."""
        if not self.s3_client:
            return
        
        try:
            # List and abort multipart uploads
            response = self.s3_client.list_multipart_uploads(
                Bucket=bucket,
                Prefix=key
            )
            
            for upload in response.get('Uploads', []):
                if upload['Key'] == key:
                    self.s3_client.abort_multipart_upload(
                        Bucket=bucket,
                        Key=key,
                        UploadId=upload['UploadId']
                    )
                    logger.info(f"Aborted multipart upload for {bucket}/{key}")
            
            # Try to delete partial object if it exists
            try:
                self.s3_client.head_object(Bucket=bucket, Key=key)
                # If object exists but processing failed, mark it
                self.s3_client.put_object_tagging(
                    Bucket=bucket,
                    Key=key,
                    Tagging={
                        'TagSet': [
                            {'Key': 'ProcessingStatus', 'Value': 'Failed'},
                            {'Key': 'FailureTime', 'Value': datetime.utcnow().isoformat()}
                        ]
                    }
                )
                logger.info(f"Tagged failed object {bucket}/{key}")
            except ClientError as e:
                if e.response['Error']['Code'] != 'NoSuchKey':
                    logger.error(f"Error checking S3 object: {e}")
        except Exception as e:
            logger.error(f"Failed to cleanup S3 uploads: {e}")
    
    def _cleanup_temp_directory(self, video_id: Optional[str] = None):
        """Clean up temporary processing directory."""
        if video_id:
            video_temp_dir = os.path.join(self.temp_dir, video_id)
            if os.path.exists(video_temp_dir):
                try:
                    shutil.rmtree(video_temp_dir)
                    logger.debug(f"Removed temp directory: {video_temp_dir}")
                except Exception as e:
                    logger.error(f"Failed to remove temp directory: {e}")
    
    def _release_resources(self, context: ErrorContext):
        """Release any locks or resources held during processing."""
        # This could be extended to release distributed locks, close connections, etc.
        if 'lock_id' in context.additional_data:
            # Release distributed lock if using one
            lock_id = context.additional_data['lock_id']
            logger.debug(f"Would release lock: {lock_id}")
        
        # Clear any cached data
        if 'cache_keys' in context.additional_data:
            for cache_key in context.additional_data['cache_keys']:
                logger.debug(f"Would clear cache key: {cache_key}")


class ErrorHandler:
    """Main error handler orchestrating all error management components."""
    
    def __init__(
        self,
        enable_retry: bool = True,
        enable_alerts: bool = True,
        enable_cleanup: bool = True,
        temp_dir: str = "/tmp/video_cropper"
    ):
        """
        Initialize error handler.
        
        Args:
            enable_retry: Enable automatic retry logic
            enable_alerts: Enable alert notifications
            enable_cleanup: Enable automatic cleanup
            temp_dir: Temporary directory for processing
        """
        self.enable_retry = enable_retry
        self.enable_cleanup = enable_cleanup
        
        self.retry_manager = RetryManager() if enable_retry else None
        self.reporter = ErrorReporter(enable_alerts=enable_alerts)
        self.cleanup_manager = CleanupManager(temp_dir=temp_dir) if enable_cleanup else None
    
    def handle_error(
        self,
        exception: Exception,
        video_id: Optional[str] = None,
        s3_bucket: Optional[str] = None,
        s3_key: Optional[str] = None,
        video_path: Optional[str] = None,
        temp_files: Optional[List[str]] = None,
        additional_data: Optional[Dict[str, Any]] = None
    ) -> ErrorContext:
        """
        Handle an error with full error management pipeline.
        
        Args:
            exception: The exception that occurred
            video_id: ID of the video being processed
            s3_bucket: S3 bucket name
            s3_key: S3 object key
            video_path: Local path to video file
            temp_files: List of temporary files
            additional_data: Additional context data
            
        Returns:
            Error context with full details
        """
        # Classify the error
        error_type, severity = ErrorClassifier.classify(exception)
        
        # Create error context
        context = ErrorContext(
            error_type=error_type,
            severity=severity,
            message=str(exception),
            exception=exception,
            traceback=traceback.format_exc(),
            video_id=video_id,
            s3_bucket=s3_bucket,
            s3_key=s3_key,
            additional_data=additional_data or {}
        )
        
        # Report the error
        self.reporter.report(context)
        
        # Perform cleanup if enabled and error is permanent
        if self.enable_cleanup and error_type in [
            ErrorType.PERMANENT_AUTH,
            ErrorType.PERMANENT_CONFIG,
            ErrorType.PERMANENT_DATA,
            ErrorType.PERMANENT_LOGIC
        ]:
            self.cleanup_manager.cleanup_failed_processing(
                context, video_path, temp_files
            )
        
        return context
    
    def with_error_handling(
        self,
        func: Callable,
        video_id: Optional[str] = None,
        s3_bucket: Optional[str] = None,
        s3_key: Optional[str] = None,
        **kwargs
    ) -> Any:
        """
        Execute a function with full error handling.
        
        Args:
            func: Function to execute
            video_id: ID of the video being processed
            s3_bucket: S3 bucket name
            s3_key: S3 object key
            **kwargs: Additional keyword arguments for the function
            
        Returns:
            Function result
            
        Raises:
            Exception: If function fails after all retries
        """
        if self.enable_retry:
            context = ErrorContext(
                error_type=ErrorType.UNKNOWN,
                severity=ErrorSeverity.MEDIUM,
                message=f"Executing {func.__name__}",
                video_id=video_id,
                s3_bucket=s3_bucket,
                s3_key=s3_key
            )
            
            try:
                return self.retry_manager.execute_with_retry(
                    func, kwargs=kwargs, context=context
                )
            except Exception as e:
                self.handle_error(
                    e,
                    video_id=video_id,
                    s3_bucket=s3_bucket,
                    s3_key=s3_key,
                    additional_data={'function': func.__name__, 'kwargs': kwargs}
                )
                raise
        else:
            try:
                return func(**kwargs)
            except Exception as e:
                self.handle_error(
                    e,
                    video_id=video_id,
                    s3_bucket=s3_bucket,
                    s3_key=s3_key,
                    additional_data={'function': func.__name__, 'kwargs': kwargs}
                )
                raise


# Singleton instance for easy import
error_handler = ErrorHandler()


if __name__ == "__main__":
    # Example usage and testing
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Test error classification
    test_errors = [
        ClientError({'Error': {'Code': 'NoSuchBucket'}}, 'GetObject'),
        ClientError({'Error': {'Code': 'ThrottlingException'}}, 'PutObject'),
        ConnectionError("Network timeout"),
        ValueError("Invalid configuration"),
        MemoryError("Out of memory")
    ]
    
    for error in test_errors:
        error_type, severity = ErrorClassifier.classify(error)
        print(f"{error.__class__.__name__}: {error_type.value} (Severity: {severity.name})")
    
    # Test error handling
    def failing_function():
        raise ClientError({'Error': {'Code': 'ThrottlingException'}}, 'PutObject')
    
    handler = ErrorHandler()
    try:
        handler.with_error_handling(
            failing_function,
            video_id="test_video_123",
            s3_bucket="test-bucket",
            s3_key="test/video.mp4"
        )
    except Exception as e:
        print(f"Function failed after retries: {e}")
