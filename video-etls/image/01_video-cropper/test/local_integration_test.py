#!/usr/bin/env python3
"""
Local integration test for the video-cropper service.

Steps:
- Read test/test_messages.json (platform, code)
- Build queue messages with input_s3_key=<platform>/<code>/video.mp4
- Publish to local RabbitMQ queue
- Run main.py with --message-limit and env configured
- Verify cropped objects exist in S3 output bucket
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

import boto3  # type: ignore
import pika  # type: ignore
from dotenv import load_dotenv  # type: ignore


SERVICE_DIR = Path(__file__).resolve().parents[1]
MAIN_PY = SERVICE_DIR / "main.py"
DEFAULT_MESSAGES = SERVICE_DIR / "test" / "test_messages.json"


def get_env(name: str, default: Optional[str] = None) -> Optional[str]:
    # Mirror defaults from ServiceConfig/AppConfig where reasonable
    defaults = {
        "RABBITMQ_HOST": "localhost",
        "RABBITMQ_PORT": "5672",
        "RABBITMQ_VHOST": "/",
        "RABBITMQ_USERNAME": "guest",
        "RABBITMQ_PASSWORD": "guest",
        "RABBITMQ_QUEUE": "video-processing",
        "AWS_REGION": "us-east-1",
        "S3_REGION": "us-east-1",
        "S3_INPUT_BUCKET": "oriane-contents",
        "S3_OUTPUT_BUCKET": "oriane-crops",
    }
    return os.getenv(name, defaults.get(name, default) if default is None else default)


def ensure_ffmpeg_available() -> None:
    from shutil import which

    if which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found in PATH. Please install ffmpeg.")


def build_boto3_client() -> Any:
    # Use env loaded from config/.env
    endpoint = (
        get_env("S3_ENDPOINT_URL")
        or get_env("AWS_ENDPOINT_URL_S3")
        or get_env("AWS_S3_ENDPOINT_URL")
        or get_env("AWS_S3_ENDPOINT")
    )
    region = get_env("S3_REGION") or get_env("AWS_REGION") or "us-east-1"

    session_kwargs: Dict[str, Any] = {
        "region_name": region,
    }
    if endpoint:
        session_kwargs["endpoint_url"] = endpoint

    return boto3.client("s3", **session_kwargs)


def purge_queue(ch, queue: str) -> None:
    # Purge queue to start clean
    ch.queue_declare(queue=queue, durable=True)
    ch.queue_purge(queue)


def publish_messages(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rabbit_host = get_env("RABBITMQ_HOST")
    rabbit_port = int(get_env("RABBITMQ_PORT") or 5672)
    rabbit_vhost = get_env("RABBITMQ_VHOST") or "/"
    rabbit_user = get_env("RABBITMQ_USERNAME") or "guest"
    rabbit_pass = get_env("RABBITMQ_PASSWORD") or "guest"
    rabbit_queue = get_env("RABBITMQ_QUEUE") or "video-processing"

    creds = pika.PlainCredentials(rabbit_user, rabbit_pass)
    params = pika.ConnectionParameters(
        host=rabbit_host,
        port=rabbit_port,
        virtual_host=rabbit_vhost,
        credentials=creds,
        heartbeat=600,
        blocked_connection_timeout=300,
    )
    connection = pika.BlockingConnection(params)
    channel = connection.channel()
    channel.queue_declare(queue=rabbit_queue, durable=True)

    # Build full messages and publish
    prepared: List[Dict[str, Any]] = []
    for idx, it in enumerate(items, start=1):
        platform = it["platform"].strip().lower()
        code = it["code"].strip()
        # Use definitive format: <platform>/<code>/video.mp4
        input_s3_key = f"{platform}/{code}/video.mp4"
        msg = {
            "video_id": code,
            "job_id": f"local-test-{idx}",
            "platform": platform,
            "code": code,
            "input_s3_key": input_s3_key,
        }

        body = json.dumps(msg).encode("utf-8")
        channel.basic_publish(
            exchange="",
            routing_key=rabbit_queue,
            body=body,
            properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
        )
        prepared.append(msg)

    connection.close()
    return prepared


def purge_all_queues() -> None:
    rabbit_host = get_env("RABBITMQ_HOST")
    rabbit_port = int(get_env("RABBITMQ_PORT") or 5672)
    rabbit_vhost = get_env("RABBITMQ_VHOST") or "/"
    rabbit_user = get_env("RABBITMQ_USERNAME") or "guest"
    rabbit_pass = get_env("RABBITMQ_PASSWORD") or "guest"
    rabbit_queue = get_env("RABBITMQ_QUEUE") or "video-processing"
    dlq_env = get_env("DLQ_QUEUE_NAME")

    retry_queue = f"{rabbit_queue}.retry"
    dlq_queue = dlq_env or f"{rabbit_queue}.dlq"
    permanent_dlq_a = f"{rabbit_queue}.permanent-dlq"
    permanent_dlq_b = f"{rabbit_queue}.failed"

    creds = pika.PlainCredentials(rabbit_user, rabbit_pass)
    params = pika.ConnectionParameters(
        host=rabbit_host,
        port=rabbit_port,
        virtual_host=rabbit_vhost,
        credentials=creds,
    )
    connection = pika.BlockingConnection(params)
    channel = connection.channel()

    def _purge(q: str) -> None:
        try:
            channel.queue_declare(queue=q, durable=True)
            channel.queue_purge(queue=q)
        except Exception:
            pass

    # Purge main and aux queues
    for q in {rabbit_queue, retry_queue, dlq_queue, permanent_dlq_a, permanent_dlq_b}:
        _purge(q)

    connection.close()


def wait_for_queue_empty(timeout_s: int) -> None:
    rabbit_host = get_env("RABBITMQ_HOST")
    rabbit_port = int(get_env("RABBITMQ_PORT") or 5672)
    rabbit_vhost = get_env("RABBITMQ_VHOST") or "/"
    rabbit_user = get_env("RABBITMQ_USERNAME") or "guest"
    rabbit_pass = get_env("RABBITMQ_PASSWORD") or "guest"
    rabbit_queue = get_env("RABBITMQ_QUEUE") or "video-processing"

    creds = pika.PlainCredentials(rabbit_user, rabbit_pass)
    params = pika.ConnectionParameters(
        host=rabbit_host,
        port=rabbit_port,
        virtual_host=rabbit_vhost,
        credentials=creds,
    )
    connection = pika.BlockingConnection(params)
    channel = connection.channel()
    start = time.time()
    while True:
        q = channel.queue_declare(queue=rabbit_queue, passive=True)
        remaining = q.method.message_count
        if remaining == 0:
            break
        if time.time() - start > timeout_s:
            connection.close()
            raise TimeoutError(f"Queue not empty after {timeout_s}s, remaining={remaining}")
        time.sleep(1)
    connection.close()


def run_main_background() -> subprocess.Popen:
    # Do not set any env here; rely on config/config.py loading config/.env
    venv_python = SERVICE_DIR / "venv" / "bin" / "python"
    python_bin = str(venv_python if venv_python.exists() else sys.executable)
    cmd = [
        python_bin,
        str(MAIN_PY),
        "--log-level",
        "INFO",
    ]

    print(f"Launching: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, cwd=str(SERVICE_DIR))
    return proc


def stop_main_process(proc: subprocess.Popen, timeout: int = 30) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.send_signal(subprocess.signal.SIGINT)
        proc.wait(timeout=timeout)
    except Exception:
        proc.kill()


def verify_outputs(prepared: List[Dict[str, Any]]) -> None:
    s3 = build_boto3_client()
    output_bucket = get_env("S3_OUTPUT_BUCKET") or "oriane-crops"
    for msg in prepared:
        key = f"{msg['platform']}/{msg['code']}/video.mp4"
        try:
            s3.head_object(Bucket=output_bucket, Key=key)
        except Exception as e:  # noqa: BLE001
            raise AssertionError(
                f"Expected cropped object not found: s3://{output_bucket}/{key}"
            ) from e


def main() -> None:
    ensure_ffmpeg_available()
    # Load service env from config/.env to mirror service behavior
    load_dotenv(SERVICE_DIR / "config" / ".env")

    # Load input messages (platform, code)
    messages_path = Path(os.getenv("TEST_MESSAGES_PATH", str(DEFAULT_MESSAGES)))
    items: List[Dict[str, Any]] = json.loads(messages_path.read_text())

    # Purge queues to avoid stale/retry messages
    purge_all_queues()

    # Publish to queue
    prepared = publish_messages(items)
    rabbit_queue = get_env("RABBITMQ_QUEUE") or "video-processing"
    print(f"Published {len(prepared)} messages to '{rabbit_queue}'")

    # Start the service without a message limit and wait until main queue is empty
    proc = run_main_background()
    try:
        wait_for_queue_empty(timeout_s=600)
    finally:
        stop_main_process(proc)

    # Verify outputs uploaded for all successful messages
    verify_outputs(prepared)
    print("All messages processed by ETL and outputs verified.")


if __name__ == "__main__":
    main()


