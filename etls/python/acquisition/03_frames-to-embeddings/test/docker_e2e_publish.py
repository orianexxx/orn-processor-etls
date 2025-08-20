from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pika


def main(messages_path: str) -> None:
    path = Path(messages_path)
    data = json.loads(path.read_text())
    if not isinstance(data, list):
        raise SystemExit("Input must be a JSON list of messages")

    host = os.getenv("RABBITMQ_HOST", "localhost")
    port = int(os.getenv("RABBITMQ_PORT", "5672"))
    user = os.getenv("RABBITMQ_USERNAME", "guest")
    pwd = os.getenv("RABBITMQ_PASSWORD", "guest")
    vhost = os.getenv("RABBITMQ_VHOST", "/")
    queue = os.getenv("RABBITMQ_QUEUE", "frames-to-embeddings")

    creds = pika.PlainCredentials(user, pwd)
    params = pika.ConnectionParameters(host=host, port=port, virtual_host=vhost, credentials=creds)
    conn = pika.BlockingConnection(params)
    ch = conn.channel()
    ch.queue_declare(queue=queue, durable=True)
    # Ensure a clean queue so the consumer processes exactly our test messages
    try:
        ch.queue_purge(queue)
    except Exception:
        pass

    count = 0
    for msg in data:
        body = json.dumps(msg).encode("utf-8")
        ch.basic_publish(exchange="", routing_key=queue, body=body, properties=pika.BasicProperties(delivery_mode=2))
        count += 1

    conn.close()
    print(count)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: docker_e2e_publish.py <messages.json>")
        raise SystemExit(2)
    main(sys.argv[1])



