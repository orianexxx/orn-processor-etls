"""
scene_frame.py - fast frame extraction processor

Extract frames from a video using ffmpeg. Defaults to dumping all frames for
speed, with optional stride. A lightweight scene-detection path is kept as an
alternative if needed.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from shutil import which
from typing import List, Optional, Tuple

import cv2  # type: ignore
import numpy as np  # type: ignore

from config.config import ServiceConfig

logger = logging.getLogger(__name__)


class VideoProcessingError(RuntimeError):
    """Raised when ffmpeg fails or is unavailable."""


class SceneFrameProcessor:
    def __init__(self, config: Optional[ServiceConfig] = None) -> None:
        self.config: ServiceConfig = config or ServiceConfig.from_env()

    def is_available(self) -> bool:
        return which("ffmpeg") is not None

    def extract_frames(
        self,
        video_path: Path,
        output_dir: Path,
        min_frames: Optional[int] = None,
        scene_thresh: Optional[float] = None,
    ) -> List[Path]:
        min_frames = int(min_frames or self.config.min_frames)
        scene_thresh = float(scene_thresh or self.config.scene_thresh)

        output_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = output_dir / "_dump_tmp"

        logger.info("[frames] Extracting frames from %s", video_path.name)

        fps, _ = self._get_video_properties(video_path)

        if self.config.extract_all_frames:
            stride = max(1, int(self.config.frame_stride))
            dumped = self._ffmpeg_dump_all(video_path, tmp_dir, stride=stride)
            kept: List[Path] = []
            seq = 1
            for cand in dumped:
                ts = self._timestamp_from_pts(cand, fps)
                dst = output_dir / f"{seq}_{ts:.2f}.png"
                try:
                    cand.replace(dst)
                    kept.append(dst)
                    seq += 1
                except Exception:
                    try:
                        import shutil as _sh
                        _sh.copyfile(cand, dst)
                        kept.append(dst)
                        seq += 1
                    except Exception:
                        continue
            if tmp_dir.exists():
                import shutil
                shutil.rmtree(tmp_dir, ignore_errors=True)
            logger.info("[frames] Wrote %d frames", len(kept))
            return kept

        # Optional scene detection path
        dumped = self._ffmpeg_scene(video_path, tmp_dir, scene_thresh)
        kept: List[Path] = []
        seq = 1
        for cand in dumped:
            img = cv2.imread(str(cand))
            if img is None:
                continue
            ts = self._timestamp_from_pts(cand, fps)
            if self._save_if_informative(img, output_dir, ts, seq):
                kept.append(output_dir / f"{seq}_{ts:.2f}.png")
                seq += 1
        if len(kept) < min_frames:
            kept = self._uniform_fallback(video_path, output_dir, min_frames, existing=len(kept))
        if tmp_dir.exists():
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        logger.info("[frames] Wrote %d frames", len(kept))
        return kept

    # ---------- internals ----------
    @staticmethod
    def _timestamp_from_pts(path: Path, fps: float) -> float:
        try:
            pts = int(path.stem)
            return pts / fps if fps > 0 else 0.0
        except Exception:
            return 0.0

    def _ffmpeg_dump_all(self, video_path: Path, tmp_dir: Path, stride: int = 1) -> List[Path]:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(tmp_dir / "%d.png")
        vf = None
        if stride > 1:
            vf = f"select='not(mod(n\\,{stride}))'"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video_path), "-vsync", "0", "-frame_pts", "1"]
        if vf:
            cmd += ["-vf", vf]
        cmd += ["-q:v", "2", pattern]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            if result.returncode != 0:
                logger.warning("[frames] ffmpeg dump failed: %s", result.stderr)
                return []
        except subprocess.TimeoutExpired:
            logger.warning("[frames] ffmpeg dump timeout")
            return []
        return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))

    def _ffmpeg_scene(self, video_path: Path, tmp_dir: Path, thresh: float) -> List[Path]:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(tmp_dir / "%d.png")
        select = f"select='gt(scene\\,{thresh})'"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-threads", "0", "-i", str(video_path), "-vf", select, "-vsync", "vfr", "-frame_pts", "1", "-q:v", "2", pattern]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if result.returncode != 0:
                logger.warning("[frames] ffmpeg scene failed: %s", result.stderr)
                return []
        except subprocess.TimeoutExpired:
            logger.warning("[frames] ffmpeg scene timeout")
            return []
        return sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))

    @staticmethod
    def _get_video_properties(video_path: Path) -> Tuple[float, int]:
        try:
            cap = cv2.VideoCapture(str(video_path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            return float(fps), total
        except Exception:
            return 25.0, 0

    def _save_if_informative(self, img: np.ndarray, out_dir: Path, ts: float, seq: int) -> bool:
        if img is None or img.size == 0:
            return False
        h, w = img.shape[:2]
        if h < 1 or w < 1:
            return False
        filename = f"{seq}_{ts:.2f}.png"
        try:
            return bool(cv2.imwrite(str(out_dir / filename), img))
        except Exception:
            return False

    def _uniform_fallback(self, video_path: Path, out_dir: Path, min_frames: int, *, existing: int) -> List[Path]:
        cap = cv2.VideoCapture(str(video_path))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if total <= 0:
            cap.release()
            return list(sorted(out_dir.glob("*.png")))
        need = max(0, min_frames - existing)
        if need <= 0:
            cap.release()
            return list(sorted(out_dir.glob("*.png")))
        step = max(1, total // need)
        idxs = list(range(0, total, step))[:need]
        paths = list(sorted(out_dir.glob("*.png")))
        seq = existing + 1
        for i in idxs:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, img = cap.read()
            if not ok or img is None:
                continue
            ts = i / fps
            if self._save_if_informative(img, out_dir, ts, seq):
                paths.append(out_dir / f"{seq}_{ts:.2f}.png")
                seq += 1
        cap.release()
        return list(sorted(paths))


