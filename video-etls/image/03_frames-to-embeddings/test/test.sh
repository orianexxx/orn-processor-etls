#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
SERVICE_DIR="$(readlink -f "${SCRIPT_DIR}/..")"

: "${FRAMES_TO_EMBEDDINGS_IMAGE:=orn-etl-frames-to-embeddings-py:latest}"

pytest -q "${SERVICE_DIR}/test/docker_e2e_test.py" -k e2e -s



