from uuid import uuid5, NAMESPACE_DNS
from src.core.json_storage import JsonStorage


def test_deterministic_video_uuid():
    s = JsonStorage()
    id1 = s.generate_video_uuid("instagram", "abc")
    id2 = s.generate_video_uuid("instagram", "abc")
    id3 = s.generate_video_uuid("instagram", "xyz")
    assert id1 == id2
    assert id1 != id3
