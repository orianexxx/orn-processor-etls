"""video_cropper.py – Reusable video cropper using ffmpeg.

Agnostic to any specific ETL. The consumer passes a config object with the
required attributes (see `VideoCropperConfigProtocol`).
"""

from __future__ import annotations

import logging
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from shutil import which
from typing import Optional, Tuple, Protocol


logger = logging.getLogger(__name__)


@dataclass
class CropResult:
    """Result of video cropping operation."""

    output_path: Path
    was_cropped: bool
    crop_rect: Optional[Tuple[int, int, int, int]] = None  # (width, height, x, y)


class VideoCropperConfigProtocol(Protocol):
    """Minimal protocol the cropper expects from a config object."""

    @property
    def tmp_dir(self) -> Path: ...

    @property
    def crop_probes(self) -> int: ...

    @property
    def crop_clip_secs(self) -> int: ...

    @property
    def crop_detect_args(self) -> str: ...

    @property
    def crop_safe_margin(self) -> int: ...

    @property
    def crop_min_ratio(self) -> float: ...

    @property
    def crop_downscale(self) -> float: ...

    @property
    def crop_hwaccel(self) -> Optional[str]: ...

    @property
    def crop_encoder(self) -> str: ...

    @property
    def crop_preset(self) -> str: ...

    @property
    def crop_tune(self) -> str: ...

    @property
    def crop_cq(self) -> int: ...

    @property
    def crop_detect_timeout(self) -> int: ...

    @property
    def crop_encode_timeout(self) -> int: ...


class VideoProcessingError(RuntimeError):
    pass


class CropDetectionError(VideoProcessingError):
    pass


class VideoEncodingError(VideoProcessingError):
    pass


class FileOperationError(VideoProcessingError):
    pass


class VideoCropper:
    """Detect borders and crop videos using ffmpeg."""

    def __init__(self, config: VideoCropperConfigProtocol) -> None:
        self.config = config

    def is_available(self) -> bool:
        return which("ffmpeg") is not None

    def crop_video(self, src: Path, dst: Optional[Path] = None) -> CropResult:
        self._validate_video_path(src)
        dst = dst or self._get_dst_path(src)
        # Always process the video to determine if cropping is needed
        # Don't skip based on local temp file existence
        logger.info("[crop] Processing %s", src.name)

        rect = self._detect_crop_ffmpeg(src)
        if rect is None:
            logger.warning(
                "[crop] %s no significant borders detected – copying", src.name
            )
            self._copy_file(src, dst)
            return CropResult(output_path=dst, was_cropped=False)

        logger.debug("[crop] %s applying crop %s", src.name, rect)
        try:
            self._run_ffmpeg_crop(src, dst, rect)
            return CropResult(output_path=dst, was_cropped=True, crop_rect=rect)
        except (VideoEncodingError, CropDetectionError) as exc:
            logger.exception("[crop] ffmpeg failed – copying original: %s", exc)
            self._copy_file(src, dst)
            return CropResult(output_path=dst, was_cropped=False)
        except Exception as exc:
            logger.exception("[crop] unexpected error – copying original: %s", exc)
            self._copy_file(src, dst)
            return CropResult(output_path=dst, was_cropped=False)

    # Internals
    def _get_dst_path(self, src: Path) -> Path:
        self.config.tmp_dir.mkdir(parents=True, exist_ok=True)
        return self.config.tmp_dir / src.name

    @staticmethod
    def _copy_file(src: Path, dst: Path) -> None:
        try:
            import shutil

            shutil.copy2(src, dst)
        except (IOError, OSError) as exc:
            raise FileOperationError(f"Failed to copy {src} to {dst}: {exc}") from exc

    @staticmethod
    def _validate_video_path(video_path: Path) -> None:
        if not video_path.exists():
            raise FileOperationError(f"Video file does not exist: {video_path}")
        if not video_path.is_file():
            raise FileOperationError(f"Path is not a file: {video_path}")
        allowed_extensions = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
        if video_path.suffix.lower() not in allowed_extensions:
            raise FileOperationError(f"Unsupported file type: {video_path.suffix}")

    def _detect_crop_ffmpeg(
        self, video_path: Path
    ) -> Optional[Tuple[int, int, int, int]]:
        """Detect crop rectangle using multiple probes for better accuracy."""
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")

        # Get video dimensions first for crop ratio calculation
        video_dims = self._probe_video_dimensions(video_path)
        if video_dims is None:
            logger.warning("Unable to probe video dimensions for crop detection")
            return None

        video_width, video_height = video_dims
        original_area = video_width * video_height

        # Collect crop values from multiple probes
        all_crop_values: list[str] = []

        for probe in range(self.config.crop_probes):
            # Calculate probe start time (distribute probes across video)
            probe_start = probe * self.config.crop_clip_secs

            # Build FFmpeg command with downscaling for performance
            scale_filter = (
                f"scale=iw*{self.config.crop_downscale}:ih*{self.config.crop_downscale}"
            )
            # Use more conservative cropdetect parameters to avoid false positives
            # Format: limit:round:reset where:
            # - limit: threshold for black level (higher = more strict)
            # - round: round crop dimensions to multiple of this value
            # - reset: reset detection after N frames of different crop
            vf_filter = f"{scale_filter},cropdetect={self.config.crop_detect_args}"

            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "info",
                "-ss",
                str(probe_start),  # Start at probe position
                "-i",
                str(video_path),
                "-t",
                str(self.config.crop_clip_secs),
                "-vf",
                vf_filter,
                "-f",
                "null",
                "-",
            ]

            if self.config.crop_hwaccel:
                cmd[2:2] = ["-hwaccel", self.config.crop_hwaccel]

            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.config.crop_detect_timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                logger.warning(f"Probe {probe + 1} timed out: {exc}")
                continue
            except subprocess.SubprocessError as exc:
                logger.warning(f"Probe {probe + 1} failed: {exc}")
                continue

            # Extract crop values from this probe
            probe_crops: list[str] = []
            for line in result.stderr.splitlines():
                if "crop=" in line:
                    crop_value = line.split("crop=")[1].split()[0]
                    probe_crops.append(crop_value)
                    logger.debug(
                        f"Probe {probe + 1} detected crop: {crop_value} from line: {line.strip()}"
                    )

            all_crop_values.extend(probe_crops)
            logger.debug(f"Probe {probe + 1}: found {len(probe_crops)} crop values")

        if not all_crop_values:
            logger.debug("No crop values detected from any probe")
            return None

        # Find most common crop value across all probes
        most_common = Counter(all_crop_values).most_common(1)[0][0]
        logger.debug(f"Most common crop value: {most_common}")

        try:
            w, h, x, y = map(int, most_common.split(":"))
        except ValueError as exc:
            logger.warning(f"Invalid crop format '{most_common}': {exc}")
            return None

        if w <= 0 or h <= 0:
            logger.debug(f"Invalid crop dimensions: {w}x{h}")
            return None

        # Scale crop values back to original resolution
        scale_factor = 1.0 / self.config.crop_downscale
        w = int(w * scale_factor)
        h = int(h * scale_factor)
        x = int(x * scale_factor)
        y = int(y * scale_factor)

        # Calculate how much area would be removed by cropping
        crop_area = w * h
        border_removal_ratio = 1.0 - (crop_area / original_area)

        # Also check if the crop is actually different from the original
        is_meaningful_crop = (
            x > 0
            or y > 0  # Crop starts away from edges
            or w < (video_width * 0.98)
            or h < (video_height * 0.98)  # Crop is significantly smaller
        )

        logger.debug(f"Original: {video_width}x{video_height}, Crop: {w}x{h}+{x}+{y}")
        logger.debug(
            f"Border removal ratio: {border_removal_ratio:.3f} (min required: {self.config.crop_min_ratio})"
        )
        logger.debug(f"Is meaningful crop: {is_meaningful_crop}")

        # Only proceed if we're removing significant borders AND it's a meaningful crop
        if border_removal_ratio < self.config.crop_min_ratio or not is_meaningful_crop:
            if not is_meaningful_crop:
                logger.info(
                    "Crop dimensions too close to original - no significant borders detected"
                )
            else:
                logger.info(
                    f"Border removal ratio {border_removal_ratio:.3f} below minimum {self.config.crop_min_ratio}, skipping"
                )
            return None

        # Apply safe margin
        margin = self.config.crop_safe_margin
        x = max(0, x - margin)
        y = max(0, y - margin)
        w += 2 * margin
        h += 2 * margin

        # Ensure crop doesn't exceed video bounds
        w = min(w, video_width - x)
        h = min(h, video_height - y)

        if w <= 0 or h <= 0:
            logger.debug(f"Invalid crop after margin adjustment: {w}x{h}")
            return None

        logger.info(
            f"Detected significant borders: cropping to {w}x{h}+{x}+{y} (removing {border_removal_ratio:.1%} of area)"
        )
        return x, y, w, h

    def _probe_video_dimensions(self, video_path: Path) -> Optional[Tuple[int, int]]:
        ffprobe = which("ffprobe")
        if not ffprobe:
            return None
        cmd = [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=s=x:p=0",
            str(video_path),
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=30, check=False
            )
            if result.returncode != 0:
                return None
            line = result.stdout.strip().splitlines()[0]
            width_str, height_str = line.split("x")
            return int(width_str), int(height_str)
        except Exception:
            return None

    def _sanitize_rect(
        self, rect: Tuple[int, int, int, int], dims: Tuple[int, int]
    ) -> Optional[Tuple[int, int, int, int]]:
        x, y, w, h = rect
        video_w, video_h = dims
        if w <= 0 or h <= 0 or video_w <= 0 or video_h <= 0:
            return None
        x = max(0, min(x, max(0, video_w - 2)))
        y = max(0, min(y, max(0, video_h - 2)))
        max_w = max(1, video_w - x)
        max_h = max(1, video_h - y)
        w = min(w, max_w)
        h = min(h, max_h)
        if w % 2 == 1:
            w -= 1
        if h % 2 == 1:
            h -= 1
        if w <= 0 or h <= 0:
            return None
        return x, y, w, h

    def _run_ffmpeg_crop(
        self, src: Path, dst: Path, rect: Tuple[int, int, int, int]
    ) -> None:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        x, y, w, h = rect
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vf",
            f"crop={w}:{h}:{x}:{y}",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            self.config.crop_encoder,
            "-preset",
            self.config.crop_preset,
            "-tune",
            self.config.crop_tune,
            "-crf",
            str(self.config.crop_cq),
            "-c:a",
            "copy",
            "-y",
            str(dst),
        ]
        if self.config.crop_hwaccel:
            cmd[2:2] = ["-hwaccel", self.config.crop_hwaccel]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self.config.crop_encode_timeout,
            check=False,
        )
        if result.returncode != 0:
            raise VideoEncodingError(f"ffmpeg crop failed: {result.stderr}")
