"""deduplication.py – frame deduplication processor

Remove near-duplicate frames using a simple perceptual hash and Hamming distance.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

import cv2  # type: ignore
import numpy as np  # type: ignore

from config.config import ServiceConfig

logger = logging.getLogger(__name__)


class DeduplicationProcessor:
    def __init__(self, config: Optional[ServiceConfig] = None) -> None:
        self.config: ServiceConfig = config or ServiceConfig.from_env()
        self.hash_threshold = 5  # Hamming distance threshold

    def remove_duplicates(self, frame_paths: List[Path]) -> List[Path]:
        if not frame_paths:
            return []
        logger.info("[dedup] Deduplicating %d frames", len(frame_paths))
        hashes = self._compute_hashes(frame_paths)
        unique: List[Path] = []
        seen: List[bytes] = []
        for p, h in zip(frame_paths, hashes):
            if h is None:
                continue
            if all(self._hamming(h, s) > self.hash_threshold for s in seen):
                unique.append(p)
                seen.append(h)
        logger.info("[dedup] Removed %d duplicates", len(frame_paths) - len(unique))
        return unique

    def _compute_hashes(self, paths: List[Path]) -> List[Optional[bytes]]:
        out: List[Optional[bytes]] = [None] * len(paths)
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as ex:
            fut = {ex.submit(self._phash, p): i for i, p in enumerate(paths)}
            for f in as_completed(fut):
                i = fut[f]
                try:
                    out[i] = f.result()
                except Exception:  # noqa: BLE001
                    out[i] = None
        return out

    @staticmethod
    def _phash(path: Path) -> Optional[bytes]:
        img = cv2.imread(str(path))
        if img is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, (8, 8), interpolation=cv2.INTER_AREA)
        avg = float(np.mean(resized))
        bits = [1 if px > avg else 0 for px in resized.flatten()]
        b = bytearray()
        for i in range(0, len(bits), 8):
            byte = 0
            for j, bit in enumerate(bits[i : i + 8]):
                byte |= (bit & 1) << (7 - j)
            b.append(byte)
        return bytes(b)

    @staticmethod
    def _hamming(a: bytes, b: bytes) -> int:
        if a is None or b is None or len(a) != len(b):
            return 9999
        return sum(bin(x ^ y).count("1") for x, y in zip(a, b))
