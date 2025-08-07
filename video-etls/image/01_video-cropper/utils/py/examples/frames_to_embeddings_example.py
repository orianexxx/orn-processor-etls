#!/usr/bin/env python3
"""
Frames to Embeddings ETL Example

Shows how to use the generic job processor for frames-to-embeddings generation tasks.
"""

import os
import sys
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass
import numpy as np

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from handlers.base_message_handler import BaseMessageHandler, BaseMessage, MessageValidationError, ProcessingError
from services.generic_job_processor import GenericJobProcessor
from clients.generic_queue_client import create_queue_client
from config.generic_config import FramesToEmbeddingsConfig


@dataclass
class FramesToEmbeddingsMessage(BaseMessage):
    """Message format for frames-to-embeddings ETL"""
    
    video_id: str
    frames_paths: List[str]  # List of frame file paths
    output_embeddings_path: Optional[str] = None
    batch_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    retry_count: int = 0
    
    def validate(self) -> None:
        """Validate frames-to-embeddings message"""
        errors = []
        
        if not self.video_id:
            errors.append("video_id field is required")
        
        if not self.frames_paths:
            errors.append("frames_paths field is required and must not be empty")
        elif not isinstance(self.frames_paths, list):
            errors.append("frames_paths must be a list")
        
        if self.retry_count < 0:
            errors.append("retry_count must be non-negative")
        
        if errors:
            raise MessageValidationError(f"FramesToEmbeddingsMessage validation failed: {'; '.join(errors)}")
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'FramesToEmbeddingsMessage':
        """Create message from dictionary"""
        return cls(
            video_id=data.get('video_id', ''),
            frames_paths=data.get('frames_paths', []),
            output_embeddings_path=data.get('output_embeddings_path'),
            batch_id=data.get('batch_id'),
            metadata=data.get('metadata'),
            retry_count=data.get('retry_count', 0)
        )


class FramesToEmbeddingsMessageHandler(BaseMessageHandler):
    """Message handler for frames-to-embeddings generation tasks"""
    
    def __init__(self, config: FramesToEmbeddingsConfig):
        super().__init__(f"frames-to-embeddings.{config.service_name}")
        self.config = config
        
        # Initialize embedding model components
        self.model = None
        self.device = self._determine_device()
        
    def parse_message(self, message_data) -> BaseMessage:
        """Parse and validate frames-to-embeddings message"""
        if isinstance(message_data, str):
            message = FramesToEmbeddingsMessage.from_json(message_data)
        elif isinstance(message_data, dict):
            message = FramesToEmbeddingsMessage.from_dict(message_data)
        else:
            raise MessageValidationError(f"Invalid message type: {type(message_data)}")
        
        self.logger.info(f"Parsed frames-to-embeddings message for {message.video_id}")
        return message
    
    def process_message_content(self, message: BaseMessage) -> Any:
        """Process frames-to-embeddings generation task"""
        if not isinstance(message, FramesToEmbeddingsMessage):
            raise ProcessingError(f"Expected FramesToEmbeddingsMessage, got {type(message)}")
        
        video_id = message.video_id
        self.logger.info(f"Starting embedding generation for {video_id}")
        
        try:
            # Mock embedding generation logic
            # In a real implementation, this would:
            # 1. Download frames from S3
            # 2. Load frames into memory
            # 3. Process frames through embedding model (CLIP, etc.)
            # 4. Generate embeddings
            # 5. Upload embeddings to S3/vector database
            
            self.logger.info(f"Processing {len(message.frames_paths)} frames for embeddings")
            
            # Simulate embedding generation
            import time
            processing_start = time.time()
            
            # Mock embedding generation in batches
            embeddings = []
            batch_size = self.config.batch_size
            total_frames = len(message.frames_paths)
            
            for i in range(0, total_frames, batch_size):
                batch_frames = message.frames_paths[i:i + batch_size]
                batch_embeddings = self._generate_mock_embeddings(batch_frames)
                embeddings.extend(batch_embeddings)
                
                self.logger.debug(f"Processed batch {i//batch_size + 1}/{(total_frames + batch_size - 1)//batch_size}")
                
                # Simulate processing time per batch
                time.sleep(0.5)
            
            processing_time = time.time() - processing_start
            
            # Mock saving embeddings
            embeddings_path = message.output_embeddings_path or f"/embeddings/{video_id}/embeddings.npy"
            
            result = {
                'video_id': video_id,
                'frames_processed': len(message.frames_paths),
                'embeddings_generated': len(embeddings),
                'embeddings_path': embeddings_path,
                'processing_time': processing_time,
                'model_name': self.config.model_name,
                'embedding_dimension': self.config.embedding_dimension,
                'batch_size': batch_size,
                'device': self.device,
                'batch_id': message.batch_id
            }
            
            self.logger.info(f"Embedding generation completed for {video_id}: {len(embeddings)} embeddings")
            return result
            
        except Exception as e:
            raise ProcessingError(f"Failed to generate embeddings for video {video_id}: {e}")
    
    def initialize(self) -> None:
        """Initialize embedding model components"""
        super().initialize()
        
        # Initialize embedding model (CLIP, etc.)
        self.logger.info("Frames-to-embeddings message handler initialized")
        
        # Mock model initialization
        self.logger.info(f"Loading model {self.config.model_name} on device {self.device}")
        self.model = f"mock_{self.config.model_name}"  # Mock model
        
        self.logger.info("Embedding model loaded successfully")
    
    def cleanup(self) -> None:
        """Clean up embedding model resources"""
        super().cleanup()
        
        # Clean up model, clear GPU memory, etc.
        if self.model:
            self.logger.info("Cleaning up embedding model")
            self.model = None
        
        self.logger.info("Frames-to-embeddings message handler cleaned up")
    
    def _determine_device(self) -> str:
        """Determine the best device for processing"""
        if self.config.device == 'auto':
            # Mock device detection
            # In real implementation, would check for CUDA, MPS, etc.
            return 'cpu'  # Mock fallback
        else:
            return self.config.device
    
    def _generate_mock_embeddings(self, frame_paths: List[str]) -> List[Dict[str, Any]]:
        """Generate mock embeddings for frames"""
        embeddings = []
        
        for frame_path in frame_paths:
            # Mock embedding generation
            # In real implementation, would load image and process through model
            mock_embedding = np.random.rand(self.config.embedding_dimension).tolist()
            
            embeddings.append({
                'frame_path': frame_path,
                'embedding': mock_embedding,
                'dimension': self.config.embedding_dimension,
                'model': self.config.model_name
            })
        
        return embeddings


def main():
    """Main entry point for frames-to-embeddings ETL"""
    try:
        # Load configuration
        config = FramesToEmbeddingsConfig()
        config.setup_logging()
        
        logger = logging.getLogger("frames-to-embeddings")
        logger.info("Starting Frames-to-Embeddings ETL service")
        
        # Create queue client
        queue_client = create_queue_client(
            client_type=config.queue_type,
            **config.get_queue_client_config()
        )
        
        # Create message handler
        message_handler = FramesToEmbeddingsMessageHandler(config)
        
        # Create and run job processor
        processor = GenericJobProcessor(
            config=config,
            queue_client=queue_client,
            message_processor=message_handler,
            message_limit=config.message_limit,
            service_name=config.service_name
        )
        
        processor.run()
        
        logger.info("Frames-to-Embeddings ETL service completed successfully")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("Frames-to-Embeddings ETL service interrupted by user")
        sys.exit(130)
        
    except Exception as e:
        logger.error(f"Fatal error in Frames-to-Embeddings ETL service: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main() 