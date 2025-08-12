"""Docker integration tests for the video-cropper image.

These tests validate that the built image is present locally and has the
expected runtime capabilities (ffmpeg available, Python deps importable,
service modules importable, and utils path present).

They use the Docker CLI via subprocess to avoid adding dependencies on the
Docker SDK in the test runner environment.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import List

import pytest


IMAGE_NAME = os.getenv("VIDEO_CROPPER_IMAGE", "orn-etl-video-cropper-py:latest")
SERVICE_WORKDIR = "/app/image/01_video-cropper"
PYTHONPATH_ENV = f"PYTHONPATH={SERVICE_WORKDIR}:/app:/app/utils/py"
VERBOSE = os.getenv("DOCKER_TEST_VERBOSE", "0").lower() in {"1", "true", "yes"}


def _require_docker() -> None:
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI not found in PATH; skipping docker integration tests")


def _fmt_cmd(cmd: List[str]) -> str:
    return " ".join(cmd)


def _run(cmd: List[str], timeout: int = 120) -> subprocess.CompletedProcess:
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


def test_image_exists_locally() -> None:
    _require_docker()
    cmd = ["docker", "image", "inspect", IMAGE_NAME]
    proc = _run(cmd)
    _assert_success(proc, cmd, context=f"Image not found locally: {IMAGE_NAME}")


def test_ffmpeg_available_in_container() -> None:
    _require_docker()
    cmd = ["docker", "run", "--rm", IMAGE_NAME, "ffmpeg", "-version"]
    proc = _run(cmd)
    _assert_success(proc, cmd, context="ffmpeg not available or failed to run in container")


def test_python_deps_importable() -> None:
    _require_docker()
    code = (
        "import boto3, numpy, cv2; import sys; sys.stdout.write('ok')"
    )
    cmd = ["docker", "run", "--rm", IMAGE_NAME, "python3", "-c", code]
    proc = _run(cmd)
    _assert_success(proc, cmd, context="Failed to import python deps")
    if VERBOSE:
        print("python_deps_importable stdout:", proc.stdout)
    assert proc.stdout.strip() == "ok", f"Unexpected output: {proc.stdout}"


def test_service_modules_importable() -> None:
    _require_docker()
    code = (
        "import sys, os; "
        "import importlib; "
        "mods=['config.config','clients.s3_client','clients.rabbitmq_client','src.border_crop']; "
        "[importlib.import_module(m) for m in mods]; "
        "print('ok')"
    )
    cmd = [
        "docker",
        "run",
        "--rm",
        "-w",
        SERVICE_WORKDIR,
        "-e",
        PYTHONPATH_ENV,
        IMAGE_NAME,
        "python3",
        "-c",
        code,
    ]
    proc = _run(cmd)
    context = (
        "Failed to import service modules.\n"
        f"WORKDIR={SERVICE_WORKDIR}\nPYTHONPATH={PYTHONPATH_ENV}\n"
    )
    _assert_success(proc, cmd, context=context)
    if VERBOSE:
        print("service_modules_importable stdout:", proc.stdout)
    assert proc.stdout.strip().endswith("ok"), f"Unexpected output: {proc.stdout}"


def test_utils_path_present() -> None:
    _require_docker()
    code = "import os; print(os.path.isdir('/app/utils/py'))"
    cmd = ["docker", "run", "--rm", IMAGE_NAME, "python3", "-c", code]
    proc = _run(cmd)
    if proc.returncode != 0 or proc.stdout.strip() != "True":
        # Gather additional diagnostics
        diag_cmd = [
            "docker",
            "run",
            "--rm",
            IMAGE_NAME,
            "bash",
            "-lc",
            "ls -la /app; echo '---'; ls -la /app/utils || true; echo '---'; ls -la /app/utils/py || true",
        ]
        diag_proc = _run(diag_cmd)
        pytest.fail(
            "utils path check failed\n"
            + f"Command: {_fmt_cmd(cmd)}\nExit: {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}\n"
            + "--- DIAGNOSTICS ---\n"
            + f"{_fmt_cmd(diag_cmd)}\nSTDOUT:\n{diag_proc.stdout}\nSTDERR:\n{diag_proc.stderr}\n"
        )
    if VERBOSE:
        print("utils_path_present stdout:", proc.stdout)


