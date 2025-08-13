from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import List

import pytest

IMAGE_NAME = os.getenv("FRAMES_TO_EMBEDDINGS_IMAGE", "orn-etl-frames-to-embeddings-py:latest")
SERVICE_WORKDIR = "/app/video-etls/image/03_frames-to-embeddings"
PYTHONPATH_ENV = f"PYTHONPATH={SERVICE_WORKDIR}:/app:/app/utils/py"
VERBOSE = os.getenv("DOCKER_TEST_VERBOSE", "0").lower() in {"1", "true", "yes"}

THIS_DIR = Path(__file__).resolve().parent
MESSAGES_PATH = THIS_DIR / "test_messages.json"
HOST_MESSAGES_DIR = str(MESSAGES_PATH.parent)
CONTAINER_DATA_DIR = "/data"
CONTAINER_MESSAGES_PATH = f"{CONTAINER_DATA_DIR}/test_messages.json"


def _require_docker() -> None:
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI not found in PATH; skipping docker E2E test")


def _fmt_cmd(cmd: List[str]) -> str:
    return " ".join(cmd)


def _run(cmd: List[str], timeout: int = 900) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    if VERBOSE:
        print("--- CMD ---\n" + _fmt_cmd(cmd))
        print("--- EXIT ---\n" + str(proc.returncode))
        print("--- STDOUT ---\n" + proc.stdout)
        print("--- STDERR ---\n" + proc.stderr)
    return proc


def _assert_success(proc: subprocess.CompletedProcess, cmd: List[str], context: str = "") -> None:
    if proc.returncode != 0:
        msg = (
            f"{context}\n"
            f"Command: {_fmt_cmd(cmd)}\n"
            f"Exit code: {proc.returncode}\n"
            f"STDOUT:\n{proc.stdout}\n"
            f"STDERR:\n{proc.stderr}\n"
        )
        pytest.fail(msg)


def _load_messages() -> list[dict]:
    data = json.loads(MESSAGES_PATH.read_text())
    if not isinstance(data, list) or not data:
        pytest.skip("No messages in test_messages.json; skipping E2E test")
    return data


@pytest.mark.e2e
@pytest.mark.timeout(900)
def test_docker_e2e_process_messages() -> None:
    _require_docker()

    messages = _load_messages()
    message_limit = len(messages)

    # 1) Publish messages to RabbitMQ using the container
    publish_cmd = [
        "docker","run","--rm","--network","host",
        "-w", SERVICE_WORKDIR,
        "-e", PYTHONPATH_ENV,
        "-e", "RABBITMQ_QUEUE=frames-to-embeddings-queue",
        "-v", f"{HOST_MESSAGES_DIR}:{CONTAINER_DATA_DIR}:ro",
        IMAGE_NAME,
        "python3","test/docker_e2e_publish.py", CONTAINER_MESSAGES_PATH,
    ]
    publish_proc = _run(publish_cmd)
    _assert_success(publish_proc, publish_cmd, context="Failed to publish messages to RabbitMQ")
    published_count = int(publish_proc.stdout.strip().splitlines()[-1]) if publish_proc.stdout.strip() else 0
    assert published_count == message_limit

    # 2) Run the service container to consume exactly N messages
    consume_cmd = [
        "docker","run","--rm","--network","host",
        "-w", SERVICE_WORKDIR,
        "-e", PYTHONPATH_ENV,
        "-e", "RABBITMQ_QUEUE=frames-to-embeddings-queue",
        IMAGE_NAME,
        "python3","main.py",
    ]
    consume_proc = _run(consume_cmd, timeout=900)
    _assert_success(consume_proc, consume_cmd, context="Service container failed while consuming messages")



