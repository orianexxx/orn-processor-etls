#!/usr/bin/env python3
"""
Video Cropper ETL Example

Shows how to use the generic job processor for video cropping tasks.
"""

import os
import sys
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from handlers.base_message_handler import BaseMessageHandler, BaseMessage, MessageValidationError, ProcessingError
from services.generic_job_processor import GenericJobProcessor
from clients.generic_queue_client import create_queue_client
from config.generic_config import VideoCropperConfig


@dataclass
class VideoCropperMessage(BaseMessage):
    """Message format for video cropper ETL"""
    
    platform: str
    code: str
    input_path: Optional[str] = None
    output_path: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    retry_count: int = 0
    
    def validate(self) -> None:
        """Validate video cropper message"""
        errors = []
        
        if not self.platform:
            errors.append("platform field is required")
        
        if not self.code:
            errors.append("code field is required")
        elif len(self.code) < 1 or len(self.code) > 255:
            errors.append("code must be between 1 and 255 characters")
        
        if self.retry_count < 0:
            errors.append("retry_count must be non-negative")
        
        if errors:
            raise MessageValidationError(f"VideoCropperMessage validation failed: {'; '.join(errors)}")
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'VideoCropperMessage':
        """Create message from dictionary"""
        return cls(
            platform=data.get('platform', ''),
            code=data.get('code', ''),
            input_path=data.get('input_path'),
            output_path=data.get('output_path'),
            metadata=data.get('metadata'),
            retry_count=data.get('retry_count', 0)
        )
    
    def get_video_id(self) -> str:
        """Get unique video identifier"""
        return f"{self.platform}:{self.code}"


class VideoCropperMessageHandler(BaseMessageHandler):
    """Message handler for video cropping tasks"""
    
    def __init__(self, config: VideoCropperConfig):
        super().__init__(f"video-cropper.{config.service_name}")
        self.config = config
        
        # Initialize any video processing components here
        # For example: S3 clients, FFmpeg wrapper, etc.
    
    def parse_message(self, message_data) -> BaseMessage:
        """Parse and validate video cropper message"""
        if isinstance(message_data, str):
            message = VideoCropperMessage.from_json(message_data)
        elif isinstance(message_data, dict):
            message = VideoCropperMessage.from_dict(message_data)
        else:
            raise MessageValidationError(f"Invalid message type: {type(message_data)}")
        
        self.logger.info(f"Parsed video cropper message for {message.get_video_id()}")
        return message
    
    def process_message_content(self, message: BaseMessage) -> Any:
        """Process video cropping task"""
        if not isinstance(message, VideoCropperMessage):
            raise ProcessingError(f"Expected VideoCropperMessage, got {type(message)}")
        
        video_id = message.get_video_id()
        self.logger.info(f"Starting video cropping for {video_id}")
        
        try:
            # Mock video processing logic
            # In a real implementation, this would:
            # 1. Download video from S3
            # 2. Run FFmpeg cropping
            # 3. Upload result to S3
            # 4. Update metadata/database
            
            self.logger.info(f"Processing video {video_id} with platform {message.platform}")
            
            # Simulate processing time
            import time
            time.sleep(1)
            
            # Mock successful result
            result = {
                'video_id': video_id,
                'input_path': message.input_path or f"s3://{self.config.input_bucket}/{message.platform}/{message.code}",
                'output_path': message.output_path or f"s3://{self.config.output_bucket}/{message.platform}/{message.code}_cropped",
                'processing_time': 1.0,
                'crop_applied': True,
                'crop_dimensions': {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}
            }
            
            self.logger.info(f"Video cropping completed for {video_id}")
            return result
            
        except Exception as e:
            raise ProcessingError(f"Failed to process video {video_id}: {e}")
    
    def initialize(self) -> None:
        """Initialize video cropper components"""
        super().initialize()
        
        # Initialize S3 clients, FFmpeg, etc.
        self.logger.info("Video cropper message handler initialized")
        
        # Validate required tools
        if not self._check_ffmpeg_available():
            raise RuntimeError("FFmpeg is not available")
    
    def cleanup(self) -> None:
        """Clean up video cropper resources"""
        super().cleanup()
        
        # Clean up temporary files, close connections, etc.
        self.logger.info("Video cropper message handler cleaned up")
    
    def _check_ffmpeg_available(self) -> bool:
        """Check if FFmpeg is available"""
        from shutil import which
        return which(self.config.ffmpeg_path) is not None


def main():
    """Main entry point for video cropper ETL"""
    try:
        # Load configuration
        config = VideoCropperConfig()
        config.setup_logging()
        
        logger = logging.getLogger("video-cropper")
        logger.info("Starting Video Cropper ETL service")
        
        # Create queue client
        queue_client = create_queue_client(
            client_type=config.queue_type,
            **config.get_queue_client_config()
        )
        
        # Create message handler
        message_handler = VideoCropperMessageHandler(config)
        
        # Create and run job processor
        processor = GenericJobProcessor(
            config=config,
            queue_client=queue_client,
            message_processor=message_handler,
            message_limit=config.message_limit,
            service_name=config.service_name
        )
        
        processor.run()
        
        logger.info("Video Cropper ETL service completed successfully")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("Video Cropper ETL service interrupted by user")
        sys.exit(130)
        
    except Exception as e:
        logger.error(f"Fatal error in Video Cropper ETL service: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main() 