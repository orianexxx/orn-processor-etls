"""
Processing components for the OrianeExtractionSDK

This package contains all the individual processors that handle different aspects
of video processing.
"""

from .border_crop import BorderCropProcessor
from .scene_frame import SceneFrameProcessor
from .deduplication import DeduplicationProcessor
from .embedding import EmbeddingProcessor

__all__ = [
    "BorderCropProcessor",
    "SceneFrameProcessor", 
    "DeduplicationProcessor",
    "EmbeddingProcessor"
]
