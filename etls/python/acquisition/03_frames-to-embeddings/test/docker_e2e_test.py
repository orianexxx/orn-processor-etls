from __future__ import annotations

import json
import os
import shutil
import subprocess
from threading import Thread
from pathlib import Path
from typing import List

import pytest

IMAGE_NAME = os.getenv(
    "FRAMES_TO_EMBEDDINGS_IMAGE", "orn-etl-frames-to-embeddings-py:latest"
)
SERVICE_WORKDIR = "/app/etls/python/acquisition/03_frames-to-embeddings"
PYTHONPATH_ENV = (
    f"PYTHONPATH={SERVICE_WORKDIR}:/app:/app/utils:/app/etls/python/_shared/utils:/app/etls/python/_shared/processors/image-to-embeddings/src:/app/etls/python/_shared"
)
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
VERBOSE = os.getenv("DOCKER_TEST_VERBOSE", "0").lower() in {"1", "true", "yes"}
# If user explicitly sets QDRANT_URL, respect it. Otherwise, prefer local during E2E unless opted out.
_use_local_qdrant = os.getenv("USE_LOCAL_QDRANT", "1").lower() in {
    "1",
    "true",
    "yes",
    "on",
}
_explicit_qdrant_url = os.getenv("QDRANT_URL")
AWS_ENV_KEYS = [
    "AWS_REGION",
    "AWS_DEFAULT_REGION",
    "AWS_PROFILE",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
]

RABBITMQ_ENV_KEYS = [
    "RABBITMQ_HOST",
    "RABBITMQ_PORT",
    "RABBITMQ_USERNAME",
    "RABBITMQ_PASSWORD",
    "RABBITMQ_VHOST",
    "RABBITMQ_QUEUE_NAME",
    "RABBITMQ_DLQ_EXCHANGE_NAME",
    "RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY",
]

THIS_DIR = Path(__file__).resolve().parent
HOST_CONFIG_DIR = str((THIS_DIR.parent / "config").resolve())
# Allow overriding the test messages path via env (so test wrapper can downsample)
_env_msg = os.getenv("TEST_MESSAGES_PATH")
if _env_msg:
    MESSAGES_PATH = Path(_env_msg).resolve()
else:
    MESSAGES_PATH = THIS_DIR / "test_messages.json"
HOST_MESSAGES_DIR = str(MESSAGES_PATH.parent)
CONTAINER_DATA_DIR = "/data"
CONTAINER_MESSAGES_PATH = f"{CONTAINER_DATA_DIR}/{MESSAGES_PATH.name}"
HOST_AWS_DIR = str(Path.home() / ".aws")
# Ensure test scripts are available inside the container regardless of image build freshness
HOST_TEST_DIR = str(THIS_DIR)


def _require_docker() -> None:
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI not found in PATH; skipping docker E2E test")


def _fmt_cmd(cmd: List[str]) -> str:
    return " ".join(cmd)


def _run(cmd: List[str], timeout: int = 900) -> subprocess.CompletedProcess:
    if VERBOSE:
        print("--- CMD ---\n" + _fmt_cmd(cmd), flush=True)

        # Stream output live
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        stdout_lines: List[str] = []
        stderr_lines: List[str] = []

        def _pump(pipe, sink):
            try:
                for line in iter(pipe.readline, ""):
                    sink.append(line)
                    print(line, end="", flush=True)
            finally:
                try:
                    pipe.close()
                except Exception:
                    pass

        t_out = Thread(target=_pump, args=(process.stdout, stdout_lines), daemon=True)
        t_err = Thread(target=_pump, args=(process.stderr, stderr_lines), daemon=True)
        t_out.start()
        t_err.start()

        try:
            return_code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            t_out.join(timeout=1)
            t_err.join(timeout=1)
            raise

        t_out.join()
        t_err.join()

        proc = subprocess.CompletedProcess(
            args=cmd,
            returncode=return_code,
            stdout="".join(stdout_lines),
            stderr="".join(stderr_lines),
        )
        print("\n--- EXIT ---\n" + str(proc.returncode), flush=True)
        return proc

    # Non-verbose: capture and return
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    return proc


def _assert_success(
    proc: subprocess.CompletedProcess, cmd: List[str], context: str = ""
) -> None:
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
    # Optional cap for faster runs
    try:
        cap = int(os.getenv("E2E_MSG_LIMIT", "0"))
    except Exception:
        cap = 0
    if cap and cap > 0:
        data = data[:cap]
    return data


@pytest.mark.e2e
@pytest.mark.timeout(900)
def test_docker_e2e_process_messages() -> None:
    _require_docker()

    messages = _load_messages()
    message_limit = len(messages)

    # 1) Publish messages to RabbitMQ using the container
    publish_cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "-w",
        SERVICE_WORKDIR,
        "-e",
        PYTHONPATH_ENV,
        "-e",
        "RABBITMQ_QUEUE=frames-to-embeddings",
        # Mount messages JSON
        "-v",
        f"{HOST_MESSAGES_DIR}:{CONTAINER_DATA_DIR}:ro",
        # Also mount the test directory so docker_e2e_publish.py is present in the container
        "-v",
        f"{HOST_TEST_DIR}:{SERVICE_WORKDIR}/test:ro",
        # Mount config (for env vars if needed)
        "-v",
        f"{HOST_CONFIG_DIR}:{SERVICE_WORKDIR}/config:ro",
    ]
    if os.path.isdir(HOST_AWS_DIR):
        publish_cmd += ["-v", f"{HOST_AWS_DIR}:/root/.aws:ro"]
    for key in AWS_ENV_KEYS:
        val = os.getenv(key)
        if val:
            publish_cmd += ["-e", f"{key}={val}"]
    # Pass RabbitMQ credentials and connection details to container
    for key in RABBITMQ_ENV_KEYS:
        val = os.getenv(key)
        if val:
            publish_cmd += ["-e", f"{key}={val}"]
    # Prefer QDRANT_HOST/PORT/SCHEME over QDRANT_URL to avoid accidental port issues.
    # If explicit QDRANT_URL is set in the environment, parse it into HOST/SCHEME/PORT.
    from urllib.parse import urlparse

    qdrant_env_flags: list[str] = []
    if _explicit_qdrant_url:
        p = urlparse(_explicit_qdrant_url)
        if p.hostname:
            qdrant_env_flags += ["-e", f"QDRANT_HOST={p.hostname}"]
        if p.scheme:
            qdrant_env_flags += ["-e", f"QDRANT_SCHEME={p.scheme}"]
        if p.port:
            qdrant_env_flags += ["-e", f"QDRANT_PORT={p.port}"]
    elif _use_local_qdrant:
        qdrant_env_flags += [
            "-e",
            "QDRANT_HOST=localhost",
            "-e",
            "QDRANT_SCHEME=http",
            "-e",
            "QDRANT_PORT=6333",
        ]
    publish_cmd += qdrant_env_flags
    publish_cmd += [
        IMAGE_NAME,
        "python3",
        "test/docker_e2e_publish.py",
        CONTAINER_MESSAGES_PATH,
    ]
    publish_proc = _run(publish_cmd)
    _assert_success(
        publish_proc, publish_cmd, context="Failed to publish messages to RabbitMQ"
    )
    published_count = (
        int(publish_proc.stdout.strip().splitlines()[-1])
        if publish_proc.stdout.strip()
        else 0
    )
    assert published_count == message_limit

    # 2) Run the service container to consume exactly N messages
    consume_cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "-w",
        SERVICE_WORKDIR,
        "-e",
        PYTHONPATH_ENV,
        "-e",
        "RABBITMQ_QUEUE=frames-to-embeddings",
        "-e",
        f"JOB_MESSAGE_LIMIT={message_limit}",
        # Mount config (for .env)
        "-v",
        f"{HOST_CONFIG_DIR}:{SERVICE_WORKDIR}/config:ro",
        # Force a stable model that doesn't require extra deps
        "-e",
        "MODEL_NAME=openai/clip-vit-base-patch32",
        "-e",
        "EMBEDDING_DIMENSION=512",
    ]
    # Ensure the service uses intended Qdrant via HOST/PORT/SCHEME
    consume_cmd += qdrant_env_flags
    if os.path.isdir(HOST_AWS_DIR):
        consume_cmd += ["-v", f"{HOST_AWS_DIR}:/root/.aws:ro"]
    for key in AWS_ENV_KEYS:
        val = os.getenv(key)
        if val:
            consume_cmd += ["-e", f"{key}={val}"]
    # Pass RabbitMQ credentials and connection details to container
    for key in RABBITMQ_ENV_KEYS:
        val = os.getenv(key)
        if val:
            consume_cmd += ["-e", f"{key}={val}"]
    if QDRANT_API_KEY:
        consume_cmd += ["-e", f"QDRANT_API_KEY={QDRANT_API_KEY}"]
    consume_cmd += [
        IMAGE_NAME,
        "python3",
        "main.py",
    ]

    # 3) Verify embeddings exist in Qdrant for those messages
    verify_cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "-w",
        SERVICE_WORKDIR,
        "-e",
        PYTHONPATH_ENV,
    ]
    # Ensure the verification step targets the same Qdrant as the service
    verify_cmd += qdrant_env_flags
    verify_cmd += [
        # Mount messages JSON
        "-v",
        f"{HOST_MESSAGES_DIR}:{CONTAINER_DATA_DIR}:ro",
        # Ensure verify script is available inside the container
        "-v",
        f"{HOST_TEST_DIR}:{SERVICE_WORKDIR}/test:ro",
        IMAGE_NAME,
        "python3",
        "test/docker_e2e_verify.py",
        CONTAINER_MESSAGES_PATH,
    ]
    consume_proc = _run(consume_cmd, timeout=900)
    _assert_success(
        consume_proc,
        consume_cmd,
        context="Service container failed while consuming messages",
    )
    verify_proc = _run(verify_cmd)
    _assert_success(verify_proc, verify_cmd, context="Verification step failed")
    verified = (
        int(verify_proc.stdout.strip().splitlines()[-1])
        if verify_proc.stdout.strip()
        else 0
    )
    assert (
        verified == message_limit
    ), f"Verified {verified} outputs != expected {message_limit}"
