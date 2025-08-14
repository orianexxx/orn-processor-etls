"""message_handler.py – Message handling for single video processing

Handles the new message format for video processing with platform and code fields,
including message validation, S3 path building, retry logic with exponential backoff,
and structured logging.
"""

import json
import logging
import time
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path
from typing import Dict, Any, Optional, Callable, TypeVar, Union
from functools import wraps

logger = logging.getLogger(__name__)


# Type variable for retry decorator
T = TypeVar('T')


class MessageValidationError(Exception):
    """Raised when message validation fails."""
    pass


class ProcessingError(Exception):
    """Raised when video processing fails."""
    pass


class Platform(Enum):
    """Supported video platforms."""
    YOUTUBE = "youtube"
    VIMEO = "vimeo"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    TWITTER = "twitter"
    FACEBOOK = "facebook"
    TWITCH = "twitch"
    DAILYMOTION = "dailymotion"
    CUSTOM = "custom"

    @classmethod
    def from_string(cls, value: str) -> 'Platform':
        """Create Platform from string value.
        
        Args:
            value: Platform string
            
        Returns:
            Platform enum value
            
        Raises:
            ValueError: If platform is not supported
        """
        value_lower = value.lower()
        for platform in cls:
            if platform.value == value_lower:
                return platform
        raise ValueError(f"Unsupported platform: {value}")


@dataclass
class VideoMessage:
    """Message format for single video processing.
    
    Attributes:
        platform: Video platform (e.g., youtube, vimeo)
        code: Unique video identifier/code for the platform
        metadata: Optional additional metadata
        retry_count: Number of times this message has been retried
        timestamp: Message creation timestamp (ISO format)
    """
    platform: str
    code: str
    metadata: Optional[Dict[str, Any]] = None
    retry_count: int = 0
    timestamp: Optional[str] = None

    def __post_init__(self):
        """Validate message after initialization."""
        self.validate()

    def validate(self) -> None:
        """Validate message fields.
        
        Raises:
            MessageValidationError: If validation fails
        """
        errors = []
        
        # Validate platform
        if not self.platform:
            errors.append("platform field is required")
        else:
            try:
                Platform.from_string(self.platform)
            except ValueError as e:
                errors.append(str(e))
        
        # Validate code
        if not self.code:
            errors.append("code field is required")
        elif not isinstance(self.code, str):
            errors.append("code must be a string")
        elif len(self.code) < 1 or len(self.code) > 255:
            errors.append("code must be between 1 and 255 characters")
        
        # Validate retry_count
        if self.retry_count < 0:
            errors.append("retry_count must be non-negative")
        
        # Validate metadata if present
        if self.metadata is not None and not isinstance(self.metadata, dict):
            errors.append("metadata must be a dictionary")
        
        if errors:
            raise MessageValidationError(f"Message validation failed: {'; '.join(errors)}")

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'VideoMessage':
        """Create VideoMessage from dictionary.
        
        Args:
            data: Message data dictionary
            
        Returns:
            VideoMessage instance
            
        Raises:
            MessageValidationError: If required fields are missing or invalid
        """
        try:
            return cls(
                platform=data.get('platform', ''),
                code=data.get('code', ''),
                metadata=data.get('metadata'),
                retry_count=data.get('retry_count', 0),
                timestamp=data.get('timestamp')
            )
        except (TypeError, ValueError) as e:
            raise MessageValidationError(f"Failed to parse message: {e}")

    @classmethod
    def from_json(cls, json_str: str) -> 'VideoMessage':
        """Create VideoMessage from JSON string.
        
        Args:
            json_str: JSON string representation
            
        Returns:
            VideoMessage instance
            
        Raises:
            MessageValidationError: If JSON is invalid or fields are missing
        """
        try:
            data = json.loads(json_str)
            return cls.from_dict(data)
        except json.JSONDecodeError as e:
            raise MessageValidationError(f"Invalid JSON: {e}")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation.
        
        Returns:
            Dictionary with message fields
        """
        return {
            'platform': self.platform,
            'code': self.code,
            'metadata': self.metadata,
            'retry_count': self.retry_count,
            'timestamp': self.timestamp
        }

    def to_json(self) -> str:
        """Convert to JSON string.
        
        Returns:
            JSON string representation
        """
        return json.dumps(self.to_dict())

    def get_video_id(self) -> str:
        """Get unique video identifier.
        
        Returns:
            Formatted video ID as platform_code
        """
        return f"{self.platform}_{self.code}"


class S3PathBuilder:
    """Builder for S3 paths based on platform and video code."""
    
    # Default bucket names
    DEFAULT_INPUT_BUCKET = "oriane-contents"
    DEFAULT_OUTPUT_BUCKET = "oriane-crops"
    
    def __init__(
        self,
        input_bucket: str = DEFAULT_INPUT_BUCKET,
        output_bucket: str = DEFAULT_OUTPUT_BUCKET,
        input_prefix: str = "videos/raw",
        output_prefix: str = "videos/processed"
    ):
        """Initialize S3 path builder.
        
        Args:
            input_bucket: Input S3 bucket name
            output_bucket: Output S3 bucket name
            input_prefix: Prefix for input paths
            output_prefix: Prefix for output paths
        """
        self.input_bucket = input_bucket
        self.output_bucket = output_bucket
        self.input_prefix = input_prefix.rstrip('/')
        self.output_prefix = output_prefix.rstrip('/')

    def build_input_path(self, message: VideoMessage, extension: str = "mp4") -> str:
        """Build S3 input path for video.
        
        Args:
            message: Video message
            extension: File extension
            
        Returns:
            S3 key path like: videos/raw/youtube/abc123/abc123.mp4
        """
        platform = message.platform.lower()
        code = message.code
        filename = f"{code}.{extension}"
        
        return f"{self.input_prefix}/{platform}/{code}/{filename}"

    def build_output_path(self, message: VideoMessage, suffix: str = "cropped", extension: str = "mp4") -> str:
        """Build S3 output path for processed video.
        
        Args:
            message: Video message
            suffix: Processing suffix (e.g., 'cropped', 'normalized')
            extension: File extension
            
        Returns:
            S3 key path like: videos/processed/youtube/abc123/abc123_cropped.mp4
        """
        platform = message.platform.lower()
        code = message.code
        filename = f"{code}_{suffix}.{extension}"
        
        return f"{self.output_prefix}/{platform}/{code}/{filename}"

    def build_metadata_path(self, message: VideoMessage, metadata_type: str = "crop_info") -> str:
        """Build S3 path for metadata files.
        
        Args:
            message: Video message
            metadata_type: Type of metadata (e.g., 'crop_info', 'processing_log')
            
        Returns:
            S3 key path like: videos/processed/youtube/abc123/metadata/abc123_crop_info.json
        """
        platform = message.platform.lower()
        code = message.code
        filename = f"{code}_{metadata_type}.json"
        
        return f"{self.output_prefix}/{platform}/{code}/metadata/{filename}"

    def parse_s3_path(self, s3_path: str) -> Dict[str, str]:
        """Parse S3 path to extract platform and code.
        
        Args:
            s3_path: S3 key path
            
        Returns:
            Dictionary with 'platform' and 'code' keys
            
        Raises:
            ValueError: If path format is invalid
        """
        parts = s3_path.strip('/').split('/')
        
        # Expected format: prefix/platform/code/filename
        if len(parts) < 4:
            raise ValueError(f"Invalid S3 path format: {s3_path}")
        
        # Find platform and code based on common prefixes
        for i, part in enumerate(parts):
            if part in [p.value for p in Platform]:
                if i + 1 < len(parts):
                    return {
                        'platform': part,
                        'code': parts[i + 1]
                    }
        
        # Fallback: assume structure is prefix/platform/code/...
        if len(parts) >= 3:
            return {
                'platform': parts[-3],
                'code': parts[-2]
            }
        
        raise ValueError(f"Could not extract platform and code from path: {s3_path}")


def retry_with_backoff(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    max_delay: float = 60.0,
    backoff_factor: float = 2.0,
    exceptions: tuple = (Exception,),
    on_retry: Optional[Callable] = None
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator for retry logic with exponential backoff.
    
    Args:
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay in seconds
        max_delay: Maximum delay in seconds
        backoff_factor: Multiplication factor for delay
        exceptions: Tuple of exceptions to catch and retry
        on_retry: Optional callback function called on each retry
        
    Returns:
        Decorated function with retry logic
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            delay = initial_delay
            last_exception = None
            
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    if attempt == max_retries:
                        logger.error(
                            f"Failed after {max_retries + 1} attempts: {func.__name__}",
                            extra={
                                'function': func.__name__,
                                'attempt': attempt + 1,
                                'max_retries': max_retries,
                                'error': str(e)
                            }
                        )
                        raise
                    
                    logger.warning(
                        f"Attempt {attempt + 1}/{max_retries + 1} failed for {func.__name__}: {e}. "
                        f"Retrying in {delay:.1f} seconds...",
                        extra={
                            'function': func.__name__,
                            'attempt': attempt + 1,
                            'max_retries': max_retries,
                            'delay': delay,
                            'error': str(e)
                        }
                    )
                    
                    if on_retry:
                        on_retry(attempt, delay, e)
                    
                    time.sleep(delay)
                    delay = min(delay * backoff_factor, max_delay)
            
            # This should never be reached, but just in case
            if last_exception:
                raise last_exception
            
        return wrapper
    return decorator


class StructuredLogger:
    """Structured logging with video identifiers."""
    
    def __init__(self, logger_name: str = __name__):
        """Initialize structured logger.
        
        Args:
            logger_name: Logger name
        """
        self.logger = logging.getLogger(logger_name)
        
        # Set up structured logging format if not already configured
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s - %(video_id)s - %(platform)s - %(code)s',
                defaults={'video_id': '', 'platform': '', 'code': ''}
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)

    def log(
        self,
        level: int,
        message: str,
        video_message: Optional[VideoMessage] = None,
        extra: Optional[Dict[str, Any]] = None
    ) -> None:
        """Log message with video context.
        
        Args:
            level: Logging level
            message: Log message
            video_message: Optional video message for context
            extra: Additional context fields
        """
        log_extra = extra or {}
        
        if video_message:
            log_extra.update({
                'video_id': video_message.get_video_id(),
                'platform': video_message.platform,
                'code': video_message.code,
                'retry_count': video_message.retry_count
            })
        
        self.logger.log(level, message, extra=log_extra)

    def debug(self, message: str, video_message: Optional[VideoMessage] = None, **kwargs):
        """Log debug message."""
        self.log(logging.DEBUG, message, video_message, kwargs)

    def info(self, message: str, video_message: Optional[VideoMessage] = None, **kwargs):
        """Log info message."""
        self.log(logging.INFO, message, video_message, kwargs)

    def warning(self, message: str, video_message: Optional[VideoMessage] = None, **kwargs):
        """Log warning message."""
        self.log(logging.WARNING, message, video_message, kwargs)

    def error(self, message: str, video_message: Optional[VideoMessage] = None, **kwargs):
        """Log error message."""
        self.log(logging.ERROR, message, video_message, kwargs)

    def critical(self, message: str, video_message: Optional[VideoMessage] = None, **kwargs):
        """Log critical message."""
        self.log(logging.CRITICAL, message, video_message, kwargs)


class MessageHandler:
    """Handler for processing video messages with retry logic."""
    
    def __init__(
        self,
        s3_path_builder: Optional[S3PathBuilder] = None,
        structured_logger: Optional[StructuredLogger] = None,
        max_retries: int = 3,
        retry_delay: float = 1.0
    ):
        """Initialize message handler.
        
        Args:
            s3_path_builder: S3 path builder instance
            structured_logger: Structured logger instance
            max_retries: Maximum retry attempts
            retry_delay: Initial retry delay
        """
        self.s3_path_builder = s3_path_builder or S3PathBuilder()
        self.logger = structured_logger or StructuredLogger(__name__)
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def parse_message(self, message_data: Union[str, Dict[str, Any]]) -> VideoMessage:
        """Parse and validate incoming message.
        
        Args:
            message_data: Raw message data (JSON string or dict)
            
        Returns:
            Validated VideoMessage instance
            
        Raises:
            MessageValidationError: If message is invalid
        """
        if isinstance(message_data, str):
            video_message = VideoMessage.from_json(message_data)
        elif isinstance(message_data, dict):
            video_message = VideoMessage.from_dict(message_data)
        else:
            raise MessageValidationError(f"Invalid message type: {type(message_data)}")
        
        self.logger.info("Message parsed successfully", video_message)
        return video_message

    @retry_with_backoff(max_retries=3, exceptions=(ProcessingError,))
    def process_message(
        self,
        video_message: VideoMessage,
        process_func: Callable[[VideoMessage], Any]
    ) -> Any:
        """Process video message with retry logic.
        
        Args:
            video_message: Video message to process
            process_func: Processing function to execute
            
        Returns:
            Processing result
            
        Raises:
            ProcessingError: If processing fails after retries
        """
        self.logger.info(f"Starting processing for video", video_message)
        
        try:
            # Build paths
            input_path = self.s3_path_builder.build_input_path(video_message)
            output_path = self.s3_path_builder.build_output_path(video_message)
            
            self.logger.debug(
                f"S3 paths built - Input: {input_path}, Output: {output_path}",
                video_message
            )
            
            # Execute processing function
            result = process_func(video_message)
            
            self.logger.info(f"Processing completed successfully", video_message)
            return result
            
        except Exception as e:
            self.logger.error(f"Processing failed: {e}", video_message)
            raise ProcessingError(f"Failed to process video {video_message.get_video_id()}: {e}")

    def handle_message(
        self,
        raw_message: Union[str, Dict[str, Any]],
        process_func: Callable[[VideoMessage], Any]
    ) -> Dict[str, Any]:
        """Handle complete message processing flow.
        
        Args:
            raw_message: Raw message data
            process_func: Processing function
            
        Returns:
            Processing result with status
        """
        result = {
            'status': 'failed',
            'video_id': None,
            'error': None,
            'result': None
        }
        
        try:
            # Parse message
            video_message = self.parse_message(raw_message)
            result['video_id'] = video_message.get_video_id()
            
            # Process with retry logic
            processing_result = self.process_message(video_message, process_func)
            
            result['status'] = 'success'
            result['result'] = processing_result
            
            self.logger.info(
                f"Message handling completed successfully",
                video_message,
                status='success'
            )
            
        except MessageValidationError as e:
            result['error'] = f"Validation error: {e}"
            self.logger.error(f"Message validation failed: {e}")
            
        except ProcessingError as e:
            result['error'] = f"Processing error: {e}"
            self.logger.error(f"Processing failed: {e}")
            
        except Exception as e:
            result['error'] = f"Unexpected error: {e}"
            self.logger.critical(f"Unexpected error during message handling: {e}")
        
        return result


# Example usage and testing
if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Example message
    test_message = {
        "platform": "youtube",
        "code": "dQw4w9WgXcQ",
        "metadata": {
            "title": "Test Video",
            "duration": 213
        }
    }
    
    # Create components
    path_builder = S3PathBuilder()
    logger = StructuredLogger(__name__)
    handler = MessageHandler(path_builder, logger)
    
    # Parse message
    video_msg = handler.parse_message(test_message)
    print(f"Video ID: {video_msg.get_video_id()}")
    
    # Build paths
    input_path = path_builder.build_input_path(video_msg)
    output_path = path_builder.build_output_path(video_msg)
    metadata_path = path_builder.build_metadata_path(video_msg)
    
    print(f"Input path: {input_path}")
    print(f"Output path: {output_path}")
    print(f"Metadata path: {metadata_path}")
    
    # Test retry decorator
    @retry_with_backoff(max_retries=2, initial_delay=0.1)
    def flaky_function(attempts=[0]):
        attempts[0] += 1
        if attempts[0] < 2:
            raise ProcessingError("Simulated failure")
        return "Success!"
    
    result = flaky_function()
    print(f"Retry test result: {result}")
