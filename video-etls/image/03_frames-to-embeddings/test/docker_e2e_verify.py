from __future__ import annotations

import json
import sys
from pathlib import Path

from qdrant_client import QdrantClient
from dotenv import load_dotenv


def main(messages_path: str) -> None:
    msgs = json.loads(Path(messages_path).read_text())
    if not isinstance(msgs, list):
        raise SystemExit("Input must be a JSON list of messages")

    import os
    load_dotenv("config/.env")
    url = os.getenv("QDRANT_URL", "http://localhost:6333")
    cli = QdrantClient(url=url)
    ok = 0
    for m in msgs:
        platform = m.get("platform")
        code = m.get("code")
        if not platform or not code:
            continue
        # verify at least one frame exists in watched_frames for this video
        try:
            res = cli.scroll(collection_name="watched_frames", with_payload=True, limit=1, scroll_filter={
            "must": [
                {"key": "platform", "match": {"value": platform}},
                {"key": "video_code", "match": {"value": code}},
            ]
        })
            points = res[0] if isinstance(res, tuple) else res
            if points:
                ok += 1
        except Exception:
            # If collection doesn't exist yet, treat as zero matches
            pass
    print(ok)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: docker_e2e_verify.py <messages.json>")
        raise SystemExit(2)
    main(sys.argv[1])



