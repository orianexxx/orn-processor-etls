#!/usr/bin/env python3
"""
Video to Frames ETL Example

Shows how to use the generic job processor for video-to-frames extraction tasks.
"""

import os
import sys
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from handlers.base_message_handler import BaseMessageHandler, BaseMessage, MessageValidationError, ProcessingError
from services.generic_job_processor import GenericJobProcessor
from clients.generic_queue_client import create_queue_client
from config.generic_config import VideoToFramesConfig


@dataclass
class VideoToFramesMessage(BaseMessage):
    """Message format for video-to-frames ETL"""
    
    video_id: str
    input_video_path: str
    output_frames_path: Optional[str] = None
    start_time: float = 0.0  # Start time in seconds
    end_time: Optional[float] = None  # End time in seconds (None = entire video)
    metadata: Optional[Dict[str, Any]] = None
    retry_count: int = 0
    
    def validate(self) -> None:
        """Validate video-to-frames message"""
        errors = []
        
        if not self.video_id:
            errors.append("video_id field is required")
        
        if not self.input_video_path:
            errors.append("input_video_path field is required")
        
        if self.start_time < 0:
            errors.append("start_time must be non-negative")
        
        if self.end_time is not None and self.end_time <= self.start_time:
            errors.append("end_time must be greater than start_time")
        
        if self.retry_count < 0:
            errors.append("retry_count must be non-negative")
        
        if errors:
            raise MessageValidationError(f"VideoToFramesMessage validation failed: {'; '.join(errors)}")
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'VideoToFramesMessage':
        """Create message from dictionary"""
        return cls(
            video_id=data.get('video_id', ''),
            input_video_path=data.get('input_video_path', ''),
            output_frames_path=data.get('output_frames_path'),
            start_time=data.get('start_time', 0.0),
            end_time=data.get('end_time'),
            metadata=data.get('metadata'),
            retry_count=data.get('retry_count', 0)
        )


class VideoToFramesMessageHandler(BaseMessageHandler):
    """Message handler for video-to-frames extraction tasks"""
    
    def __init__(self, config: VideoToFramesConfig):
        super().__init__(f"video-to-frames.{config.service_name}")
        self.config = config
        
        # Initialize frame extraction components
        self.temp_dir = Path(getattr(config, 'temp_dir', '/tmp'))
        self.temp_dir.mkdir(exist_ok=True)
    
    def parse_message(self, message_data) -> BaseMessage:
        """Parse and validate video-to-frames message"""
        if isinstance(message_data, str):
            message = VideoToFramesMessage.from_json(message_data)
        elif isinstance(message_data, dict):
            message = VideoToFramesMessage.from_dict(message_data)
        else:
            raise MessageValidationError(f"Invalid message type: {type(message_data)}")
        
        self.logger.info(f"Parsed video-to-frames message for {message.video_id}")
        return message
    
    def process_message_content(self, message: BaseMessage) -> Any:
        """Process video-to-frames extraction task"""
        if not isinstance(message, VideoToFramesMessage):
            raise ProcessingError(f"Expected VideoToFramesMessage, got {type(message)}")
        
        video_id = message.video_id
        self.logger.info(f"Starting frame extraction for {video_id}")
        
        try:
            # Mock frame extraction logic
            # In a real implementation, this would:
            # 1. Download video from S3
            # 2. Use FFmpeg to extract frames
            # 3. Upload frames to S3
            # 4. Generate frame metadata
            
            self.logger.info(f"Extracting frames from {message.input_video_path}")
            
            # Simulate frame extraction
            import time
            processing_start = time.time()
            
            # Mock frame extraction parameters
            fps = self.config.frames_per_second
            duration = (message.end_time or 60.0) - message.start_time  # Mock 60s duration
            expected_frames = int(duration * fps)
            
            # Simulate processing time
            time.sleep(2)
            
            # Mock extracted frames
            frames = []
            for i in range(expected_frames):
                frame_timestamp = message.start_time + (i / fps)
                frame_path = f"{message.output_frames_path or f'/frames/{video_id}'}/frame_{i:06d}.{self.config.frame_format}"
                frames.append({
                    'frame_index': i,
                    'timestamp': frame_timestamp,
                    'path': frame_path,
                    'format': self.config.frame_format,
                    'quality': self.config.frame_quality
                })
            
            processing_time = time.time() - processing_start
            
            result = {
                'video_id': video_id,
                'input_path': message.input_video_path,
                'frames_extracted': len(frames),
                'frames': frames,
                'processing_time': processing_time,
                'fps': fps,
                'duration_processed': duration,
                'frame_format': self.config.frame_format,
                'frame_quality': self.config.frame_quality
            }
            
            self.logger.info(f"Frame extraction completed for {video_id}: {len(frames)} frames")
            return result
            
        except Exception as e:
            raise ProcessingError(f"Failed to extract frames from video {video_id}: {e}")
    
    def initialize(self) -> None:
        """Initialize frame extraction components"""
        super().initialize()
        
        # Initialize FFmpeg, S3 clients, etc.
        self.logger.info("Video-to-frames message handler initialized")
        
        # Validate required tools
        if not self._check_ffmpeg_available():
            raise RuntimeError("FFmpeg is not available")
    
    def cleanup(self) -> None:
        """Clean up frame extraction resources"""
        super().cleanup()
        
        # Clean up temporary files
        self.logger.info("Video-to-frames message handler cleaned up")
    
    def _check_ffmpeg_available(self) -> bool:
        """Check if FFmpeg is available"""
        from shutil import which
        return which('ffmpeg') is not None


def main():
    """Main entry point for video-to-frames ETL"""
    try:
        # Load configuration
        config = VideoToFramesConfig()
        config.setup_logging()
        
        logger = logging.getLogger("video-to-frames")
        logger.info("Starting Video-to-Frames ETL service")
        
        # Create queue client
        queue_client = create_queue_client(
            client_type=config.queue_type,
            **config.get_queue_client_config()
        )
        
        # Create message handler
        message_handler = VideoToFramesMessageHandler(config)
        
        # Create and run job processor
        processor = GenericJobProcessor(
            config=config,
            queue_client=queue_client,
            message_processor=message_handler,
            message_limit=config.message_limit,
            service_name=config.service_name
        )
        
        processor.run()
        
        logger.info("Video-to-Frames ETL service completed successfully")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("Video-to-Frames ETL service interrupted by user")
        sys.exit(130)
        
    except Exception as e:
        logger.error(f"Fatal error in Video-to-Frames ETL service: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main() 