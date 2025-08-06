"""
Border crop processor for the OrianeExtractionSDK

This processor handles GPU-accelerated border cropping of videos.
"""

import subprocess
from pathlib import Path
from typing import Optional, Tuple
from shutil import which

from ..config import SDKConfig
from ..exceptions import VideoProcessingError
from ..utils import get_logger, profile_operation

logger = get_logger(__name__)


class BorderCropProcessor:
    """Processor for GPU-accelerated border cropping"""
    
    def __init__(self, config: SDKConfig):
        self.config = config
    
    @profile_operation
    def crop_video(self, src: Path, dst: Optional[Path] = None) -> Path:
        """
        Detect crop rectangle and re-encode one video
        
        Args:
            src: Source video path
            dst: Destination path (defaults to tmp_dir/video_name)
            
        Returns:
            Path to the processed video
        """
        dst = self._get_dst_path(src) if dst is None else dst
        
        if dst.exists():
            logger.debug(f"[crop] Skip existing {dst.name}")
            return dst
        
        logger.info(f"[crop] Processing {src.name}")
        
        # Detect borders
        rect = self._detect_crop_ffmpeg(src)
        
        # Apply crop or copy original
        if rect:
            logger.debug(f"[crop] {src.name} detected borders ✂️ applying crop {rect}")
            try:
                self._run_ffmpeg_crop(src, dst, rect)
            except Exception as e:
                logger.exception(f"❌ [crop] ffmpeg failed – falling back to copy: {e}")
                self._copy_file(src, dst)
        else:
            logger.warning(f"⚠️ [crop] {src.name} no borders detected 📋 copying original")
            self._copy_file(src, dst)
        
        return dst
    
    def _get_dst_path(self, src: Path) -> Path:
        """Get destination path in tmp directory"""
        self.config.tmp_dir.mkdir(parents=True, exist_ok=True)
        return self.config.tmp_dir / src.name
    
    def _copy_file(self, src: Path, dst: Path) -> None:
        """Copy file from source to destination"""
        dst.write_bytes(src.read_bytes())
    
    def _detect_crop_ffmpeg(self, video_path: Path) -> Optional[Tuple[int, int, int, int]]:
        """
        Detect crop rectangle using ffmpeg cropdetect filter
        
        Returns:
            Tuple of (x, y, width, height) or None if no crop detected
        """
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        
        # Build cropdetect command
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "info",
            "-i", str(video_path),
            "-t", str(self.config.crop_clip_secs),  # Analyze first N seconds
            "-vf", f"cropdetect={self.config.crop_detect_args}",
            "-f", "null",
            "-"
        ]
        
        if self.config.crop_hwaccel:
            cmd.insert(3, "-hwaccel")
            cmd.insert(4, self.config.crop_hwaccel)
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60
            )
            
            # Parse cropdetect output
            crop_values = []
            for line in result.stderr.split('\n'):
                if 'crop=' in line:
                    # Extract crop parameters from line like: crop=1920:1080:0:0
                    crop_part = line.split('crop=')[1].split()[0]
                    crop_values.append(crop_part)
            
            if not crop_values:
                return None
            
            # Use the most common crop value
            from collections import Counter
            most_common = Counter(crop_values).most_common(1)[0][0]
            
            # Parse crop string: w:h:x:y
            parts = most_common.split(':')
            if len(parts) == 4:
                w, h, x, y = map(int, parts)
                
                # Validate crop dimensions
                if w <= 0 or h <= 0:
                    logger.warning(f"[crop] Invalid crop dimensions for {video_path.name}: w={w}, h={h}")
                    return None
                
                # Apply safe margin but ensure dimensions remain valid
                margin = self.config.crop_safe_margin
                x = max(0, x - margin)
                y = max(0, y - margin)
                w = w + 2 * margin
                h = h + 2 * margin
                
                # Final validation
                if w <= 0 or h <= 0:
                    logger.warning(f"[crop] Invalid crop dimensions after margin for {video_path.name}: w={w}, h={h}")
                    return None
                
                return (x, y, w, h)
            
        except subprocess.TimeoutExpired:
            logger.warning(f"[crop] Cropdetect timeout for {video_path.name}")
        except Exception as e:
            logger.warning(f"[crop] Cropdetect failed for {video_path.name}: {e}")
        
        return None
    
    def _run_ffmpeg_crop(
        self, 
        src: Path, 
        dst: Path, 
        rect: Tuple[int, int, int, int]
    ) -> None:
        """
        Run ffmpeg crop operation
        
        Args:
            src: Source video path
            dst: Destination video path
            rect: Crop rectangle (x, y, width, height)
        """
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        
        x, y, w, h = rect
        
        # Build ffmpeg command
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-i", str(src),
            "-vf", f"crop={w}:{h}:{x}:{y}",
            "-c:v", self.config.crop_encoder,
            "-preset", self.config.crop_preset,
            "-tune", self.config.crop_tune,
            "-crf", str(self.config.crop_cq),
            "-c:a", "copy",  # Copy audio without re-encoding
            "-y",  # Overwrite output
            str(dst)
        ]
        
        if self.config.crop_hwaccel:
            cmd.insert(3, "-hwaccel")
            cmd.insert(4, self.config.crop_hwaccel)
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )
            
            if result.returncode != 0:
                raise VideoProcessingError(f"ffmpeg crop failed: {result.stderr}")
                
        except subprocess.TimeoutExpired:
            raise VideoProcessingError(f"ffmpeg crop timeout for {src.name}")
        except Exception as e:
            raise VideoProcessingError(f"ffmpeg crop error: {e}")
    
    def is_available(self) -> bool:
        """Check if ffmpeg is available"""
        return which("ffmpeg") is not None
