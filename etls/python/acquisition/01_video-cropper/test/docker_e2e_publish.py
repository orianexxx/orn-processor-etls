#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pika  # type: ignore
from dotenv import load_dotenv  # type: ignore


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: docker_e2e_publish.py <messages_json_path>", file=sys.stderr)
        sys.exit(2)

    messages_path = Path(sys.argv[1])
    if not messages_path.exists():
        print(f"Messages file not found: {messages_path}", file=sys.stderr)
        sys.exit(2)

    # Load service env
    load_dotenv("config/.env")

    host = os.getenv("RABBITMQ_HOST", "localhost")
    port = int(os.getenv("RABBITMQ_PORT", "5672"))
    vhost = os.getenv("RABBITMQ_VHOST", "/")
    user = os.getenv("RABBITMQ_USERNAME", "guest")
    pwd = os.getenv("RABBITMQ_PASSWORD", "guest")
    queue = os.getenv("RABBITMQ_QUEUE", "video-processing")

    creds = pika.PlainCredentials(user, pwd)
    params = pika.ConnectionParameters(
        host=host,
        port=port,
        virtual_host=vhost,
        credentials=creds,
        heartbeat=600,
        blocked_connection_timeout=300,
    )

    conn = pika.BlockingConnection(params)
    ch = conn.channel()
    # Don't create queues - just use existing ones
    # ch.queue_purge(queue)  # Also don't purge in case other tests are running

    items = json.loads(messages_path.read_text())
    idx = 0
    for it in items:
        idx += 1
        platform = str(it["platform"]).strip().lower()
        code = str(it["code"]).strip()
        body = json.dumps(
            {
                "video_id": code,
                "job_id": f"docker-e2e-{idx}",
                "platform": platform,
                "code": code,
            }
        ).encode("utf-8")
        ch.basic_publish(
            exchange="",
            routing_key=queue,
            body=body,
            properties=pika.BasicProperties(
                delivery_mode=2, content_type="application/json"
            ),
        )

    conn.close()
    print(idx)


if __name__ == "__main__":
    main()
