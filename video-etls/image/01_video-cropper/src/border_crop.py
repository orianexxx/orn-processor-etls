"""border_crop.py – border crop processor

Provides `BorderCropProcessor`, a lightweight, standalone helper able to
analyse a video with ffmpeg's *cropdetect* filter and re-encode it
without coloured borders.

The implementation purposefully avoids external project-level
dependencies so it can be reused in other autonomous ETLs.
"""

from __future__ import annotations

import logging
import subprocess
from collections import Counter
from pathlib import Path
from shutil import which
from typing import Optional, Tuple
import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from config.config import ServiceConfig

logger = logging.getLogger(__name__)


def profile_operation(func):  # noqa: D401
    """No-op decorator kept for backward compatibility."""

    def wrapper(*args, **kwargs):  # type: ignore[override]
        return func(*args, **kwargs)

    return wrapper


class VideoProcessingError(RuntimeError):
    """Raised when ffmpeg fails or is unavailable."""


class BorderCropProcessor:
    """Detect borders and crop videos using *ffmpeg*."""

    def __init__(self, config: Optional[ServiceConfig] = None) -> None:
        # If no explicit config provided, derive it from environment variables
        self.config: ServiceConfig = config or ServiceConfig.from_env()

    # ---------------------------------------------------------------------
    # Public helpers
    # ---------------------------------------------------------------------

    def is_available(self) -> bool:
        """Return ``True`` when `ffmpeg` exists in the current *PATH*."""
        return which("ffmpeg") is not None

    @profile_operation
    def crop_video(self, src: Path, dst: Optional[Path] = None) -> Path:
        """Crop *src* video and write the result to *dst*.

        When *dst* is omitted it will default to
        ``config.tmp_dir / src.name``.
        """
        dst = dst or self._get_dst_path(src)

        if dst.exists():
            logger.debug("[crop] Skip existing %s", dst.name)
            return dst

        logger.info("[crop] Processing %s", src.name)

        rect = self._detect_crop_ffmpeg(src)
        if rect is None:
            logger.warning("⚠️  [crop] %s no borders detected – copying", src.name)
            self._copy_file(src, dst)
            return dst

        # Sanitize crop rectangle against source dimensions and codec constraints
        video_dims = self._probe_video_dimensions(src)
        if video_dims is None:
            logger.warning("⚠️  [crop] %s unable to probe dimensions – copying", src.name)
            self._copy_file(src, dst)
            return dst

        rect = self._sanitize_rect(rect, video_dims)
        if rect is None:
            logger.warning("⚠️  [crop] %s invalid crop after sanitize – copying", src.name)
            self._copy_file(src, dst)
            return dst

        logger.debug("[crop] %s applying crop %s", src.name, rect)
        try:
            self._run_ffmpeg_crop(src, dst, rect)
        except Exception as exc:  # pylint: disable=broad-except
            logger.exception("❌  [crop] ffmpeg failed – copying original: %s", exc)
            self._copy_file(src, dst)

        return dst

    # ------------------------------------------------------------------
    # Internals helpers
    # ------------------------------------------------------------------

    def _get_dst_path(self, src: Path) -> Path:
        self.config.tmp_dir.mkdir(parents=True, exist_ok=True)
        return self.config.tmp_dir / src.name

    @staticmethod
    def _copy_file(src: Path, dst: Path) -> None:
        dst.write_bytes(src.read_bytes())

    # ------------------------------------------------------------------
    # ffmpeg helpers
    # ------------------------------------------------------------------

    def _detect_crop_ffmpeg(self, video_path: Path) -> Optional[Tuple[int, int, int, int]]:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")

        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "info",
            "-i",
            str(video_path),
            "-t",
            str(self.config.crop_clip_secs),
            "-vf",
            f"cropdetect={self.config.crop_detect_args}",
            "-f",
            "null",
            "-",
        ]

        if self.config.crop_hwaccel:
            cmd[2:2] = ["-hwaccel", self.config.crop_hwaccel]

        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired as exc:
            logger.warning("[crop] cropdetect timeout for %s", video_path.name)
            raise VideoProcessingError("cropdetect timed-out") from exc

        crop_values: list[str] = []
        for line in result.stderr.splitlines():
            if "crop=" in line:
                crop_values.append(line.split("crop=")[1].split()[0])

        if not crop_values:
            return None

        most_common = Counter(crop_values).most_common(1)[0][0]
        try:
            w, h, x, y = map(int, most_common.split(":"))
        except ValueError:
            return None

        if w <= 0 or h <= 0:
            return None

        margin = self.config.crop_safe_margin
        x = max(0, x - margin)
        y = max(0, y - margin)
        w += 2 * margin
        h += 2 * margin
        if w <= 0 or h <= 0:
            return None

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
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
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

        # Guard non-positive
        if w <= 0 or h <= 0 or video_w <= 0 or video_h <= 0:
            return None

        # Clamp x/y within frame
        x = max(0, min(x, max(0, video_w - 2)))
        y = max(0, min(y, max(0, video_h - 2)))

        # Clamp width/height to remaining frame from x/y
        max_w = max(1, video_w - x)
        max_h = max(1, video_h - y)
        w = min(w, max_w)
        h = min(h, max_h)

        # Ensure even dimensions for typical yuv420p
        if w % 2 == 1:
            w -= 1
        if h % 2 == 1:
            h -= 1

        if w <= 0 or h <= 0:
            return None

        return x, y, w, h

    def _run_ffmpeg_crop(self, src: Path, dst: Path, rect: Tuple[int, int, int, int]) -> None:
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
            # Enforce a widely-compatible pixel format to avoid color artifacts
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

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise VideoProcessingError(f"ffmpeg crop failed: {result.stderr}")

