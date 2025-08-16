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
    from urllib.parse import urlparse
    load_dotenv("config/.env")

    # Resolve Qdrant URL similar to ServiceConfig:
    # 1) Respect explicit QDRANT_URL
    # 2) Else derive from QDRANT_HOST[/SCHEME]/[PORT]
    explicit_url = os.getenv("QDRANT_URL")
    if explicit_url:
        url = explicit_url
    else:
        q_host_env = (os.getenv("QDRANT_HOST") or "").strip()
        if q_host_env.endswith("/"):
            q_host_env = q_host_env[:-1]
        q_port_env = os.getenv("QDRANT_PORT") or os.getenv("QDRANT_HTTP_PORT")
        q_scheme_env = os.getenv("QDRANT_SCHEME")

        if "://" in q_host_env:
            parsed = urlparse(q_host_env)
            host_only = parsed.hostname or ""
            parsed_port = parsed.port
            parsed_scheme = parsed.scheme or None
        else:
            host_only = q_host_env or "localhost"
            parsed_port = None
            parsed_scheme = None

        if q_scheme_env:
            scheme = q_scheme_env
        elif parsed_scheme:
            scheme = parsed_scheme
        else:
            scheme = "http" if host_only in {"", "localhost", "127.0.0.1"} else "https"

        explicit_port = q_port_env if (os.getenv("QDRANT_PORT") or os.getenv("QDRANT_HTTP_PORT")) else None
        port = explicit_port or (str(parsed_port) if parsed_port else None)

        if port and (scheme != "https" or explicit_port):
            url = f"{scheme}://{host_only}:{port}"
        else:
            url = f"{scheme}://{host_only}"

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



