#!/usr/bin/env python3
"""
Generic Configuration for ETL Services

Provides a flexible configuration system that can be used across different ETL services.
"""

import os
import logging
from typing import Dict, Any, Optional, Protocol, runtime_checkable
from dataclasses import dataclass, field
from abc import ABC, abstractmethod


@runtime_checkable
class ETLConfig(Protocol):
    """Protocol for ETL configuration"""
    
    @property
    def queue_url(self) -> str:
        """Queue URL for message processing"""
        ...
    
    @property
    def health_check_port(self) -> int:
        """Port for health check server"""
        ...


@dataclass
class BaseETLConfig:
    """
    Base configuration class for ETL services
    
    Provides common configuration options that all ETL services need.
    Can be extended by specific ETL services for their custom needs.
    """
    
    # Queue configuration
    queue_url: str = field(default_factory=lambda: os.getenv('QUEUE_URL', ''))
    queue_type: str = field(default_factory=lambda: os.getenv('QUEUE_TYPE', 'sqs'))
    
    # Health check configuration
    health_check_port: int = field(default_factory=lambda: int(os.getenv('HEALTH_CHECK_PORT', '8080')))
    
    # AWS configuration (for SQS)
    aws_region: str = field(default_factory=lambda: os.getenv('AWS_REGION', 'us-east-1'))
    aws_access_key_id: Optional[str] = field(default_factory=lambda: os.getenv('AWS_ACCESS_KEY_ID'))
    aws_secret_access_key: Optional[str] = field(default_factory=lambda: os.getenv('AWS_SECRET_ACCESS_KEY'))
    
    # RabbitMQ configuration
    rabbitmq_url: Optional[str] = field(default_factory=lambda: os.getenv('RABBITMQ_URL'))
    
    # Processing configuration
    max_retries: int = field(default_factory=lambda: int(os.getenv('MAX_RETRIES', '3')))
    retry_delay: float = field(default_factory=lambda: float(os.getenv('RETRY_DELAY', '1.0')))
    message_limit: Optional[int] = field(default_factory=lambda: int(os.getenv('MESSAGE_LIMIT', '0')) or None)
    
    # Logging configuration
    log_level: str = field(default_factory=lambda: os.getenv('LOG_LEVEL', 'INFO'))
    
    # Service identification
    service_name: str = field(default_factory=lambda: os.getenv('SERVICE_NAME', 'generic-etl'))
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        self.validate()
    
    def validate(self) -> None:
        """Validate configuration values"""
        errors = []
        
        # Validate required fields
        if not self.queue_url:
            errors.append("queue_url is required")
        
        if not self.service_name:
            errors.append("service_name is required")
        
        # Validate queue type
        if self.queue_type not in ['sqs', 'rabbitmq', 'mock']:
            errors.append(f"queue_type must be one of: sqs, rabbitmq, mock. Got: {self.queue_type}")
        
        # Validate SQS configuration
        if self.queue_type == 'sqs':
            if not self.aws_region:
                errors.append("aws_region is required for SQS")
        
        # Validate RabbitMQ configuration
        if self.queue_type == 'rabbitmq':
            if not self.rabbitmq_url:
                errors.append("rabbitmq_url is required for RabbitMQ")
        
        # Validate numeric values
        if self.health_check_port <= 0 or self.health_check_port > 65535:
            errors.append(f"health_check_port must be between 1 and 65535. Got: {self.health_check_port}")
        
        if self.max_retries < 0:
            errors.append(f"max_retries must be non-negative. Got: {self.max_retries}")
        
        if self.retry_delay < 0:
            errors.append(f"retry_delay must be non-negative. Got: {self.retry_delay}")
        
        if self.message_limit is not None and self.message_limit <= 0:
            errors.append(f"message_limit must be positive or None. Got: {self.message_limit}")
        
        # Validate log level
        valid_log_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if self.log_level.upper() not in valid_log_levels:
            errors.append(f"log_level must be one of: {valid_log_levels}. Got: {self.log_level}")
        
        if errors:
            raise ValueError(f"Configuration validation failed: {'; '.join(errors)}")
    
    def get_queue_client_config(self) -> Dict[str, Any]:
        """Get configuration for queue client"""
        if self.queue_type == 'sqs':
            return {
                'aws_access_key_id': self.aws_access_key_id,
                'aws_secret_access_key': self.aws_secret_access_key,
                'region_name': self.aws_region
            }
        elif self.queue_type == 'rabbitmq':
            return {
                'connection_url': self.rabbitmq_url
            }
        else:  # mock
            return {}
    
    def setup_logging(self) -> None:
        """Setup logging configuration"""
        logging.basicConfig(
            level=getattr(logging, self.log_level.upper()),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        logger = logging.getLogger(self.service_name)
        logger.info(f"Logging configured for {self.service_name} at level {self.log_level}")
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary"""
        return {
            'queue_url': self.queue_url,
            'queue_type': self.queue_type,
            'health_check_port': self.health_check_port,
            'aws_region': self.aws_region,
            'max_retries': self.max_retries,
            'retry_delay': self.retry_delay,
            'message_limit': self.message_limit,
            'log_level': self.log_level,
            'service_name': self.service_name
        }


class VideoCropperConfig(BaseETLConfig):
    """Configuration specific to video cropper ETL"""
    
    # Video processing configuration
    input_bucket: str = field(default_factory=lambda: os.getenv('INPUT_BUCKET', ''))
    output_bucket: str = field(default_factory=lambda: os.getenv('OUTPUT_BUCKET', ''))
    temp_dir: str = field(default_factory=lambda: os.getenv('TEMP_DIR', '/tmp'))
    
    # FFmpeg configuration
    ffmpeg_path: str = field(default_factory=lambda: os.getenv('FFMPEG_PATH', 'ffmpeg'))
    crop_preset: str = field(default_factory=lambda: os.getenv('CROP_PRESET', 'medium'))
    crop_crf: int = field(default_factory=lambda: int(os.getenv('CROP_CRF', '23')))
    
    def validate(self) -> None:
        """Validate video cropper specific configuration"""
        super().validate()
        
        errors = []
        
        if not self.input_bucket:
            errors.append("input_bucket is required for video cropper")
        
        if not self.output_bucket:
            errors.append("output_bucket is required for video cropper")
        
        if self.crop_crf < 0 or self.crop_crf > 51:
            errors.append(f"crop_crf must be between 0 and 51. Got: {self.crop_crf}")
        
        if errors:
            raise ValueError(f"VideoCropperConfig validation failed: {'; '.join(errors)}")


class VideoToFramesConfig(BaseETLConfig):
    """Configuration specific to video-to-frames ETL"""
    
    # Frame extraction configuration
    frames_per_second: float = field(default_factory=lambda: float(os.getenv('FRAMES_PER_SECOND', '1.0')))
    frame_format: str = field(default_factory=lambda: os.getenv('FRAME_FORMAT', 'jpg'))
    frame_quality: int = field(default_factory=lambda: int(os.getenv('FRAME_QUALITY', '95')))
    
    def validate(self) -> None:
        """Validate video-to-frames specific configuration"""
        super().validate()
        
        errors = []
        
        if self.frames_per_second <= 0:
            errors.append(f"frames_per_second must be positive. Got: {self.frames_per_second}")
        
        if self.frame_format not in ['jpg', 'png', 'bmp']:
            errors.append(f"frame_format must be one of: jpg, png, bmp. Got: {self.frame_format}")
        
        if self.frame_quality < 1 or self.frame_quality > 100:
            errors.append(f"frame_quality must be between 1 and 100. Got: {self.frame_quality}")
        
        if errors:
            raise ValueError(f"VideoToFramesConfig validation failed: {'; '.join(errors)}")


class FramesToEmbeddingsConfig(BaseETLConfig):
    """Configuration specific to frames-to-embeddings ETL"""
    
    # Embedding configuration
    model_name: str = field(default_factory=lambda: os.getenv('MODEL_NAME', 'clip-vit-base-patch32'))
    embedding_dimension: int = field(default_factory=lambda: int(os.getenv('EMBEDDING_DIMENSION', '512')))
    batch_size: int = field(default_factory=lambda: int(os.getenv('BATCH_SIZE', '32')))
    device: str = field(default_factory=lambda: os.getenv('DEVICE', 'auto'))
    
    def validate(self) -> None:
        """Validate frames-to-embeddings specific configuration"""
        super().validate()
        
        errors = []
        
        if not self.model_name:
            errors.append("model_name is required for embeddings")
        
        if self.embedding_dimension <= 0:
            errors.append(f"embedding_dimension must be positive. Got: {self.embedding_dimension}")
        
        if self.batch_size <= 0:
            errors.append(f"batch_size must be positive. Got: {self.batch_size}")
        
        if self.device not in ['auto', 'cpu', 'cuda', 'mps']:
            errors.append(f"device must be one of: auto, cpu, cuda, mps. Got: {self.device}")
        
        if errors:
            raise ValueError(f"FramesToEmbeddingsConfig validation failed: {'; '.join(errors)}")


def create_config(service_type: str, **kwargs) -> BaseETLConfig:
    """
    Factory function to create configuration objects
    
    Args:
        service_type: Type of service ('video-cropper', 'video-to-frames', 'frames-to-embeddings', 'generic')
        **kwargs: Additional configuration parameters
        
    Returns:
        Configuration object
    """
    service_type = service_type.lower()
    
    if service_type == 'video-cropper':
        return VideoCropperConfig(**kwargs)
    elif service_type == 'video-to-frames':
        return VideoToFramesConfig(**kwargs)
    elif service_type == 'frames-to-embeddings':
        return FramesToEmbeddingsConfig(**kwargs)
    elif service_type == 'generic':
        return BaseETLConfig(**kwargs)
    else:
        raise ValueError(f"Unsupported service type: {service_type}") 