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
        # Derive precise time base; fallback to fps-derived seconds
        timebase = self._get_timebase_seconds(video_path)
        if not timebase or timebase <= 0:
            timebase = 1.0 / fps if fps > 0 else 0.0

        if self.config.extract_all_frames:
            stride = max(1, int(self.config.frame_stride))
            dumped = self._ffmpeg_dump_all(video_path, tmp_dir, stride=stride)
            # Compute timestamps from PTS in filenames
            pts_times = self._compute_ts_from_pts_files(dumped, timebase, fps)
            kept: List[Path] = self._rename_dumped_with_ts(dumped, pts_times, output_dir)
            # Ensure sequence numbers follow ascending timestamps strictly
            kept = self._resequence_by_timestamp(output_dir)
            if tmp_dir.exists():
                import shutil
                shutil.rmtree(tmp_dir, ignore_errors=True)
            logger.info("[frames] Wrote %d frames", len(kept))
            return kept

        # Optional scene detection path (use showinfo to get precise pts_time seconds)
        dumped, pts_times = self._ffmpeg_scene(video_path, tmp_dir, scene_thresh)
        kept: List[Path] = self._rename_dumped_with_ts(dumped, pts_times, output_dir)
        if len(kept) < min_frames:
            kept = self._uniform_fallback(video_path, output_dir, min_frames, existing=len(kept))
        # Ensure final ordering is by timestamp with resequenced names
        kept = self._resequence_by_timestamp(output_dir)
        if tmp_dir.exists():
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        logger.info("[frames] Wrote %d frames", len(kept))
        return kept

    # ---------- internals ----------
    @staticmethod
    def _compute_ts_from_pts_files(dumped: List[Path], timebase_seconds: float, fps: float) -> List[float]:
        """Compute seconds from PTS-coded filenames using time base.

        If time base is invalid, fallback to fps-based approximation.
        """
        out: List[float] = []
        for p in dumped:
            try:
                pts = int(p.stem)
                if timebase_seconds and timebase_seconds > 0:
                    out.append(float(pts) * timebase_seconds)
                elif fps and fps > 0:
                    out.append(float(pts) / float(fps))
                else:
                    out.append(0.0)
            except Exception:
                out.append(0.0)
        return out

    def _ffmpeg_dump_all(self, video_path: Path, tmp_dir: Path, stride: int = 1) -> List[Path]:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(tmp_dir / "%d.png")
        vf = None
        if stride > 1:
            vf = f"select='not(mod(n\\,{stride}))'"
        # Use -frame_pts 1 to encode PTS in filenames for accurate time mapping
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video_path), "-vsync", "vfr", "-frame_pts", "1"]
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
        dumped = sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
        return dumped

    def _ffmpeg_scene(self, video_path: Path, tmp_dir: Path, thresh: float) -> Tuple[List[Path], List[float]]:
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            raise VideoProcessingError("ffmpeg not found in PATH")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        pattern = str(tmp_dir / "%d.png")
        # Use showinfo so we can parse pts_time directly; do not rely on -frame_pts
        vf = f"select='gt(scene\\,{thresh})',showinfo"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "info", "-threads", "0", "-i", str(video_path), "-vf", vf, "-vsync", "vfr", "-q:v", "2", pattern]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if result.returncode != 0:
                logger.warning("[frames] ffmpeg scene failed: %s", result.stderr)
                return [], []
        except subprocess.TimeoutExpired:
            logger.warning("[frames] ffmpeg scene timeout")
            return [], []
        dumped = sorted(tmp_dir.glob("*.png"), key=lambda p: int(p.stem))
        # Parse pts_time values from showinfo output (stderr)
        pts_times = self._extract_pts_times_from_showinfo(result.stderr)
        # If counts mismatch, truncate to the min to preserve alignment
        if pts_times and len(pts_times) != len(dumped):
            m = min(len(pts_times), len(dumped))
            pts_times = pts_times[:m]
            dumped = dumped[:m]
        return dumped, pts_times

    @staticmethod
    def _get_timebase_seconds(video_path: Path) -> Optional[float]:
        """Return stream time base in seconds per tick using ffprobe.

        Falls back to None when unavailable.
        """
        ffprobe = which("ffprobe")
        if not ffprobe:
            return None
        try:
            # Output like: 1/90000 or 1001/60000
            cmd = [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=time_base",
                "-of",
                "csv=p=0",
                str(video_path),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                return None
            tb = result.stdout.strip().splitlines()[0].strip()
            if "/" in tb:
                num_str, den_str = tb.split("/", 1)
                num = float(num_str)
                den = float(den_str)
                if den != 0:
                    return num / den
            # Sometimes printed as a float already
            return float(tb)
        except Exception:
            return None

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

    def _resequence_by_timestamp(self, out_dir: Path) -> List[Path]:
        """Rename saved frames so sequence numbers strictly follow timestamp ascending.

        Returns the updated, sorted list of Paths.
        """
        files = list(sorted(out_dir.glob("*.png")))
        if not files:
            return []

        def _parse_ts(p: Path) -> float:
            try:
                name = p.stem
                # Expect format: <seq>_<seconds>
                parts = name.split("_", 1)
                if len(parts) == 2:
                    return float(parts[1])
            except Exception:
                pass
            return float("inf")

        items = [(p, _parse_ts(p)) for p in files]
        # Sort by timestamp asc, then by original name for stability
        items.sort(key=lambda t: (t[1], t[0].name))

        # First move to unique temp names to avoid collisions during renames
        temps: list[tuple[Path, Path, float]] = []
        for idx, (p, ts) in enumerate(items):
            tmp = out_dir / f".tmp_{idx:05d}_{p.name}"
            try:
                p.rename(tmp)
            except Exception:
                # If rename fails, leave as-is and proceed
                tmp = p
            temps.append((tmp, p, ts))

        # Now rename temp files to final sequenced names
        result: List[Path] = []
        seq = 1
        for tmp, original, ts in temps:
            final = out_dir / f"{seq}_{(ts if ts != float('inf') else 0.0):.2f}.png"
            seq += 1
            try:
                if tmp != final:
                    tmp.rename(final)
                result.append(final)
            except Exception:
                # Fallback: if rename fails, keep temp/original as-is
                result.append(tmp if tmp.exists() else original)

        return result

    def _rename_dumped_with_ts(self, dumped: List[Path], pts_times: List[float], output_dir: Path) -> List[Path]:
        """Rename dumped PNGs into output_dir with sequential numbers and accurate seconds.

        If no pts_times available or lengths mismatch, fall back to 0.00 seconds.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        kept: List[Path] = []
        if not dumped:
            return kept
        use_ts = pts_times if pts_times and len(pts_times) == len(dumped) else None
        # Pair and sort by timestamp ascending to avoid 0.01 then 0.00 ordering issues
        pairs = []
        if use_ts:
            for i, cand in enumerate(dumped):
                ts = max(0.0, float(use_ts[i]))
                pairs.append((ts, i, cand))
            pairs.sort(key=lambda t: (t[0], t[1]))
        else:
            for i, cand in enumerate(dumped):
                pairs.append((0.0, i, cand))
        for seq, (ts, _i, cand) in enumerate(pairs, start=1):
            dst = output_dir / f"{seq}_{ts:.2f}.png"
            try:
                cand.replace(dst)
            except Exception:
                try:
                    import shutil as _sh
                    _sh.copyfile(cand, dst)
                except Exception:
                    continue
            kept.append(dst)
        return kept

    @staticmethod
    def _extract_pts_times_from_showinfo(stderr: str) -> List[float]:
        """Extract pts_time values (seconds) from ffmpeg showinfo output."""
        import re
        pts_times: List[float] = []
        if not stderr:
            return pts_times
        pattern = re.compile(r"pts_time:([0-9]+\.[0-9]+)")
        for line in stderr.splitlines():
            m = pattern.search(line)
            if m:
                try:
                    pts_times.append(float(m.group(1)))
                except Exception:
                    continue
        return pts_times


