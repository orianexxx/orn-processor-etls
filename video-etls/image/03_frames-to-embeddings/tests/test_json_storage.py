from pathlib import Path
from src.core.json_storage import JsonStorage


def test_video_and_frames_json_roundtrip(tmp_path: Path):
    storage = JsonStorage(tmp_path)
    vid = storage.add_video("instagram", "code123")
    assert vid
    storage.add_frames(vid, "instagram", "code123", [
        {"id": "f1", "frame_number": 1, "frame_second": 0.1, "path": "a.png"},
        {"id": "f2", "frame_number": 2, "frame_second": 0.2, "path": "b.png"},
    ])
    v = storage.get_video("instagram", "code123")
    assert v and v["id"] == vid
    frames = storage.get_video_frames(vid)
    assert len(frames) == 2
