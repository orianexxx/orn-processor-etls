"""json_storage.py – Thread-safe JSON metadata storage shared across ETLs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid5, NAMESPACE_DNS
import threading


class JsonStorage:
    def __init__(self, base_dir: Path = Path("./qdrant")):
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.videos_file = self.base_dir / "watched_videos.json"
        self.frames_file = self.base_dir / "watched_frames.json"
        self._lock = threading.Lock()
        self._ensure_files()

    def _ensure_files(self) -> None:
        for file_path in [self.videos_file, self.frames_file]:
            if not file_path.exists():
                file_path.write_text("[]")

    def _read_json(self, file_path: Path) -> List[Dict[str, Any]]:
        try:
            with open(file_path, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            return []

    def _write_json(self, file_path: Path, data: List[Dict[str, Any]]) -> None:
        with open(file_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

    def generate_video_uuid(self, platform: str, code: str) -> str:
        return str(uuid5(NAMESPACE_DNS, f"{platform}_{code}"))

    def add_video(self, platform: str, code: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        video_id = self.generate_video_uuid(platform, code)
        with self._lock:
            videos = self._read_json(self.videos_file)
            existing = next((v for v in videos if v["id"] == video_id), None)
            if existing:
                existing["updated_at"] = datetime.now(timezone.utc).isoformat()
                existing["process_count"] = existing.get("process_count", 0) + 1
                if metadata:
                    existing["metadata"] = {**existing.get("metadata", {}), **metadata}
            else:
                video_entry = {
                    "id": video_id,
                    "platform": platform,
                    "code": code,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "process_count": 1,
                    "metadata": metadata or {},
                }
                videos.append(video_entry)
            self._write_json(self.videos_file, videos)
        return video_id

    def update_video_stats(
        self,
        video_id: str,
        *,
        number_of_frames: int,
        duration_seconds: Optional[float],
        size_bytes: int,
    ) -> None:
        with self._lock:
            videos = self._read_json(self.videos_file)
            existing = next((v for v in videos if v["id"] == video_id), None)
            if not existing:
                existing = {
                    "id": video_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "process_count": 0,
                    "metadata": {},
                }
                videos.append(existing)
            existing["number_of_frames"] = int(number_of_frames)
            existing["duration_seconds"] = float(duration_seconds) if duration_seconds is not None else None
            existing["size_bytes"] = int(size_bytes)
            existing["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._write_json(self.videos_file, videos)

    def add_frames(self, video_id: str, platform: str, code: str, frame_data: List[Dict[str, Any]]) -> None:
        with self._lock:
            frames = self._read_json(self.frames_file)
            frames = [f for f in frames if f.get("video_id") != video_id]
            timestamp = datetime.now(timezone.utc).isoformat()
            for frame in frame_data:
                frame_entry = {
                    "id": frame["id"],
                    "video_id": video_id,
                    "platform": platform,
                    "code": code,
                    "frame_number": frame.get("frame_number", 0),
                    "frame_second": frame.get("frame_second"),
                    "path": frame.get("path", ""),
                    "has_embedding": True,
                    "created_at": timestamp,
                }
                frames.append(frame_entry)
            self._write_json(self.frames_file, frames)

    def get_video(self, platform: str, code: str) -> Optional[Dict[str, Any]]:
        video_id = self.generate_video_uuid(platform, code)
        videos = self._read_json(self.videos_file)
        return next((v for v in videos if v["id"] == video_id), None)

    def get_video_frames(self, video_id: str) -> List[Dict[str, Any]]:
        frames = self._read_json(self.frames_file)
        return [f for f in frames if f.get("video_id") == video_id]


