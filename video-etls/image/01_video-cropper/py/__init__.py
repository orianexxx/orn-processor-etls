"""Package initialization for the video cropper service.

Exposes the main classes and utilities so they can be imported directly
from the ``video_cropper`` package.
"""

from .config import ServiceConfig  # noqa: F401
from .border_crop import BorderCropProcessor  # noqa: F401

