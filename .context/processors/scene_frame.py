"""
Scene frame processor for the OrianeExtractionSDK

This processor handles scene frame extraction from videos using ffmpeg.
"""

import subprocess
import cv2
import numpy as np
from pathlib import Path
from typing import List, Optional, Tuple
from shutil import which

from ..config import SDKConfig
from ..exceptions import VideoProcessingError
from ..utils import get_logger, profile_operation

logger = get_logger(__name__)


class SceneFrameProcessor:
    """Processor for scene frame extraction"""
    
    def __init__(self, config: SDKConfig):
        self.config = config
        self.gpu_available = self._check_gpu_availability()
    
    @profile_operation
    def extract_frames(
        self,
        video_path: Path,
        output_dir: Path,
        min_frames: Optional[int] = None,
        scene_thresh: Optional[float] = None
    ) -> List[Path]:
        """
        Extract cleaned, chronological PNG frames from a video
        
        Args:
            video_path: Path to the video file
            output_dir: Directory to save extracted frames
            min_frames: Minimum number of frames to extract
            scene_thresh: Scene detection threshold
            
        Returns:
            List of extracted frame paths
        """
        min_frames = min_frames or self.config.min_frames
        scene_thresh = scene_thresh or self.config.scene_thresh
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"🎬 [extract] Starting scene extraction for {video_path.name}")
        
        # 1. Initial candidate frames via ffmpeg scene detection
        logger.debug(f"🔍 [extract] Initiating ffmpeg scene detection with threshold={scene_thresh}")
        
        # Log video file information
        try:
            file_size_mb = video_path.stat().st_size / (1024 * 1024)
            logger.debug(f"📁 [extract] Video file: {video_path.name} ({file_size_mb:.1f} MB)")
        except Exception:
            logger.debug(f"📁 [extract] Video file: {video_path.name} (size unknown)")
        
        tmp_scene = output_dir / "_scene_tmp"
        scene_paths = self._ffmpeg_scene_frames(video_path, tmp_scene, scene_thresh)
        logger.debug(f"✅ [extract] ffmpeg identified {len(scene_paths)} potential scene changes")
        
        # 2. Get video properties
        fps, total_frames = self._get_video_properties(video_path)
        
        # 3. Process scene frames
        kept_frames = []
        seq_idx = 1
        
        for scene_path in scene_paths:
            # Get timestamp from filename
            pts = int(scene_path.stem)
            timestamp = pts / fps if fps > 0 else 0
            
            # Read frame
            img = cv2.imread(str(scene_path))
            if img is None:
                continue
            
            # Process and save frame
            if self._process_and_save_frame(img, output_dir, timestamp, seq_idx):
                kept_frames.append(output_dir / f"{seq_idx}_{timestamp:.2f}.png")
                seq_idx += 1
        
        # 4. Fallback to uniform sampling if not enough frames
        if len(kept_frames) < min_frames:
            logger.warning(f"⚠️ [extract] Only {len(kept_frames)} frames from scene detection, "
                          f"falling back to uniform sampling")
            kept_frames = self._uniform_sampling_fallback(
                video_path, output_dir, min_frames, existing_count=len(kept_frames)
            )
        
        # Clean up temporary files
        if tmp_scene.exists():
            import shutil
            shutil.rmtree(tmp_scene)
        
        logger.info(f"✅ [extract] Extracted {len(kept_frames)} frames from {video_path.name}")
        return kept_frames
    
    def _ffmpeg_scene_frames(self, video_path: Path, tmp_dir: Path, thresh: float) -> List[Path]:
        """Extract scene frames using ffmpeg with smart GPU/CPU selection"""
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        
        tmp_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(tmp_dir / "%d.png")
        
        # Escape comma in select filter
        select = f"select='gt(scene\\,{thresh})'"
        
        # Determine if we should use GPU or CPU
        use_gpu = self._should_use_gpu(video_path)
        
        if use_gpu:
            logger.debug("🚀 [extract] Using GPU-accelerated scene detection")
            frames = self._gpu_scene_detection(ffmpeg, video_path, tmp_dir, select, pattern)
            if frames:
                return frames
            else:
                logger.warning("🔄 [extract] GPU failed, falling back to CPU")
        else:
            logger.debug("🖥️ [extract] Using CPU-only scene detection (smart selection)")
        
        # CPU-only version (either selected or fallback)
        return self._cpu_scene_detection(ffmpeg, video_path, tmp_dir, select, pattern)
    
    def _should_use_gpu(self, video_path: Path) -> bool:
        """Determine if GPU should be used based on configuration and file size"""
        # Check if GPU acceleration is forced off
        if self.config.force_cpu_scene_detection:
            logger.debug("🔒 [GPU] CPU mode forced via configuration")
            return False
        
        # Check if GPU is available
        if not self.gpu_available:
            logger.debug("❌ [GPU] GPU not available on this system")
            return False
        
        # Check if smart selection is enabled
        if not self.config.enable_smart_gpu_selection:
            logger.debug("🚀 [GPU] Smart selection disabled, using GPU")
            return True  # Use GPU if available and not forced off
        
        # Smart selection based on file size
        try:
            file_size_mb = video_path.stat().st_size / (1024 * 1024)
            threshold = self.config.gpu_size_threshold_mb
            
            if file_size_mb >= threshold:
                logger.debug(f"📊 [GPU] File size {file_size_mb:.1f}MB >= {threshold}MB threshold, using GPU")
                return True
            else:
                logger.debug(f"📊 [GPU] File size {file_size_mb:.1f}MB < {threshold}MB threshold, using CPU")
                return False
        except Exception as e:
            logger.debug(f"⚠️ [GPU] Cannot determine file size ({e}), defaulting to CPU")
            # If we can't get file size, default to CPU for safety
            return False
    
    def _gpu_scene_detection(self, ffmpeg: str, video_path: Path, tmp_dir: Path, select: str, pattern: str) -> List[Path]:
        """GPU-accelerated scene detection with multiple strategy attempts"""
        # Strategy 1: Try optimized GPU command without hwdownload
        cmd_gpu_optimized = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-hwaccel", "cuda",
            "-i", str(video_path),
            "-vf", select,
            "-vsync", "vfr",
            "-frame_pts", "1",
            "-q:v", "2",
            pattern
        ]
        
        try:
            logger.debug("🔧 [GPU] Trying optimized GPU command (without hwdownload)")
            result = subprocess.run(cmd_gpu_optimized, capture_output=True, text=True, timeout=300)
            if result.returncode == 0:
                logger.debug("✅ [extract] Optimized GPU scene detection successful")
                return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
            else:
                logger.debug(f"⚠️ [GPU] Optimized command failed: {result.stderr}")
        except subprocess.TimeoutExpired:
            logger.warning("⏱️ [extract] Optimized GPU scene detection timeout")
        except Exception as e:
            logger.debug(f"⚠️ [GPU] Optimized command error: {e}")
        
        # Strategy 2: Try original corrected command with hwdownload
        cmd_gpu_original = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-hwaccel", "cuda",
            "-hwaccel_output_format", "cuda",
            "-i", str(video_path),
            "-vf", f"hwdownload,format=nv12,{select}",
            "-vsync", "vfr",
            "-frame_pts", "1",
            "-q:v", "2",
            pattern
        ]
        
        try:
            logger.debug("🔧 [GPU] Trying original corrected command (with hwdownload)")
            result = subprocess.run(cmd_gpu_original, capture_output=True, text=True, timeout=300)
            if result.returncode == 0:
                logger.debug("✅ [extract] Original GPU scene detection successful")
                return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
            else:
                logger.warning(f"❌ [extract] Original GPU command failed: {result.stderr}")
        except subprocess.TimeoutExpired:
            logger.warning("⏱️ [extract] Original GPU scene detection timeout")
        except Exception as e:
            logger.warning(f"❌ [extract] Original GPU command error: {e}")
        
        # Strategy 3: Try minimal GPU command
        cmd_gpu_minimal = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-hwaccel", "cuda",
            "-i", str(video_path),
            "-vf", f"hwdownload,{select}",
            "-vsync", "vfr",
            "-frame_pts", "1",
            "-q:v", "2",
            pattern
        ]
        
        try:
            logger.debug("🔧 [GPU] Trying minimal GPU command")
            result = subprocess.run(cmd_gpu_minimal, capture_output=True, text=True, timeout=300)
            if result.returncode == 0:
                logger.debug("✅ [extract] Minimal GPU scene detection successful")
                return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
            else:
                logger.warning(f"❌ [extract] Minimal GPU command failed: {result.stderr}")
        except subprocess.TimeoutExpired:
            logger.warning("⏱️ [extract] Minimal GPU scene detection timeout")
        except Exception as e:
            logger.warning(f"❌ [extract] Minimal GPU command error: {e}")
        
        logger.warning("🔄 [GPU] All GPU strategies failed")
        return []
    
    def _cpu_scene_detection(self, ffmpeg: str, video_path: Path, tmp_dir: Path, select: str, pattern: str) -> List[Path]:
        """CPU-only scene detection"""
        cmd_cpu = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-threads", "0",  # Use all available threads
            "-i", str(video_path),
            "-vf", select,
            "-vsync", "vfr",
            "-frame_pts", "1",
            "-q:v", "2",
            pattern
        ]
        
        try:
            result = subprocess.run(cmd_cpu, capture_output=True, text=True, timeout=300)
            if result.returncode != 0:
                logger.warning(f"❌ [extract] CPU scene detection failed: {result.stderr}")
                return []
        except subprocess.TimeoutExpired:
            logger.warning("⏱️ [extract] CPU scene detection timeout")
            return []
        
        return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
    
    def _get_video_properties(self, video_path: Path) -> Tuple[float, int]:
        """Get video FPS and total frame count"""
        try:
            cap = cv2.VideoCapture(str(video_path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            return fps, total_frames
        except Exception as e:
            logger.warning(f"Failed to get video properties: {e}")
            return 25.0, 0
    
    def _process_and_save_frame(
        self, 
        img: np.ndarray, 
        output_dir: Path, 
        timestamp: float, 
        seq_idx: int
    ) -> bool:
        """Process and save a frame if it's informative"""
        if img is None:
            return False
        
        # Detect and crop inner borders
        rect = self._detect_inner_crop(img)
        if rect:
            x, y, w, h = rect
            if w > 0 and h > 0:
                img = img[y:y+h, x:x+w]
        
        # Check if frame is informative
        if img.shape[0] < 1 or img.shape[1] < 1:
            return False
        
        if self._is_solid_color(img) or self._is_mono(img):
            return False
        
        # Save frame
        filename = f"{seq_idx}_{timestamp:.2f}.png"
        try:
            cv2.imwrite(str(output_dir / filename), img)
            return True
        except Exception as e:
            logger.warning(f"Failed to save frame {filename}: {e}")
            return False
    
    def _detect_inner_crop(self, img: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        """Detect letter-box/pillar-box borders"""
        if img is None:
            return None
        
        h, w = img.shape[:2]
        if h == 0 or w == 0:
            return None
        
        # Ensure 3-channel BGR
        if img.ndim == 2:
            img_bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        elif img.shape[2] == 4:
            img_bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        else:
            img_bgr = img
        
        def _is_blank_line(line: np.ndarray) -> bool:
            med = np.median(line, axis=0)
            return np.all(np.sum(np.abs(line.astype(np.int32) - med.astype(np.int32)), axis=1) <= self.config.tolerance)
        
        # Find crop boundaries
        x0 = next((x for x in range(w) if not _is_blank_line(img_bgr[:, x, :])), w)
        x1 = next((x for x in range(w - 1, -1, -1) if not _is_blank_line(img_bgr[:, x, :])), 0)
        y0 = next((y for y in range(h) if not _is_blank_line(img_bgr[y, :, :])), h)
        y1 = next((y for y in range(h - 1, -1, -1) if not _is_blank_line(img_bgr[y, :, :])), 0)
        
        if x0 >= x1 or y0 >= y1:
            return None
        
        return x0, y0, x1 - x0, y1 - y0
    
    def _is_solid_color(self, img: np.ndarray) -> bool:
        """Check if image is solid color using optimized vectorized operations"""
        if img is None:
            return True
        
        h, w = img.shape[:2]
        if h < self.config.solid_min_dim or w < self.config.solid_min_dim:
            return self._is_mono(img)
        
        # Use vectorized operations for better performance
        if img.ndim == 3 and img.shape[2] == 3:
            # Calculate std for all channels at once
            std_per_channel = np.std(img, axis=(0, 1))
            return np.all(std_per_channel < self.config.solid_std_thresh)
        else:
            # Fallback for other formats
            return np.std(img) < self.config.solid_std_thresh
    
    def _is_mono(self, img: np.ndarray) -> bool:
        """Check if image is monochrome"""
        if img is None:
            return True
        
        if img.ndim == 3 and img.shape[2] == 3:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        elif img.ndim == 2:
            gray = img
        else:
            return False
        
        return np.all(gray == gray[0, 0])
    
    def _uniform_sampling_fallback(
        self, 
        video_path: Path, 
        output_dir: Path, 
        min_frames: int, 
        existing_count: int = 0
    ) -> List[Path]:
        """Fallback to uniform sampling when scene detection fails"""
        cap = cv2.VideoCapture(str(video_path))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        
        if total_frames <= 0:
            cap.release()
            return []
        
        # Calculate frame indices for uniform sampling
        frames_needed = min_frames - existing_count
        if frames_needed <= 0:
            cap.release()
            return list(output_dir.glob("*.png"))
        
        step = max(1, total_frames // frames_needed)
        frame_indices = list(range(0, total_frames, step))[:frames_needed]
        
        kept_frames = list(output_dir.glob("*.png"))
        seq_idx = existing_count + 1
        
        for frame_idx in frame_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, img = cap.read()
            
            if not ret or img is None:
                continue
            
            timestamp = frame_idx / fps
            if self._process_and_save_frame(img, output_dir, timestamp, seq_idx):
                kept_frames.append(output_dir / f"{seq_idx}_{timestamp:.2f}.png")
                seq_idx += 1
        
        cap.release()
        return kept_frames
    
    def is_available(self) -> bool:
        """Check if ffmpeg is available"""
        return which("ffmpeg") is not None
    
    def _check_gpu_availability(self) -> bool:
        """Check if GPU acceleration is available"""
        try:
            # Check if nvidia-smi is available
            result = subprocess.run(
                ["nvidia-smi", "-L"], 
                capture_output=True, 
                text=True, 
                timeout=5
            )
            if result.returncode != 0:
                return False
            
            # Check if ffmpeg supports CUDA
            ffmpeg = which("ffmpeg")
            if not ffmpeg:
                return False
            
            result = subprocess.run(
                [ffmpeg, "-hwaccels"], 
                capture_output=True, 
                text=True, 
                timeout=5
            )
            
            if result.returncode == 0 and "cuda" in result.stdout.lower():
                logger.debug("✅ GPU acceleration available")
                return True
            else:
                logger.debug("❌ GPU acceleration not available")
                return False
                
        except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
            logger.debug(f"❌ GPU check failed: {e}")
            return False
