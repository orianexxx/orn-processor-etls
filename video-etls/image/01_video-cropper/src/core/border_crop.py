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

