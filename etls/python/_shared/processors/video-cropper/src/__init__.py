"""Video Cropper Processor Package.

Intelligent video cropping processor with FFmpeg border detection.
"""

from .config import VideoCropperConfig
from .processor import (
    VideoCropper,
    CropResult,
    VideoProcessingError,
    CropDetectionError,
    VideoEncodingError,
    FileOperationError,
)
from .parallel_processor import (
    ParallelVideoCropper,
    VideoMetrics,
    ProcessingReport,
)



__version__ = "0.1.0"
__all__ = [
    "VideoCropper",
    "CropResult",
    "VideoCropperConfig",
    "VideoProcessingError",
    "CropDetectionError",
    "VideoEncodingError",
    "FileOperationError",
    "ParallelVideoCropper",
    "VideoMetrics",
    "ProcessingReport",
]
