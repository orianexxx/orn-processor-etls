#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "$SCRIPT_DIR/../../../..")"
SERVICE_DIR_IN_IMG="/app/video-etls/image/03_frames-to-embeddings"
TEST_DIR_HOST="$SCRIPT_DIR"
TEST_MESSAGES_JSON="$TEST_DIR_HOST/test_messages.json"

# Image name
IMAGE_NAME="${IMAGE_NAME:-orn-etl-frames-to-embeddings-py:latest}"
export FRAMES_TO_EMBEDDINGS_IMAGE="$IMAGE_NAME"

# Optionally load service .env to export AWS and other vars to host env
ENV_FILE="$REPO_ROOT/video-etls/image/03_frames-to-embeddings/config/.env"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  echo "[e2e] Loaded env from $ENV_FILE"
fi

# RabbitMQ connection
RABBITMQ_HOST="${RABBITMQ_HOST:-127.0.0.1}"
RABBITMQ_PORT="${RABBITMQ_PORT:-5672}"

# Qdrant connection (derive from QDRANT_URL if provided)
QDRANT_HOST="${QDRANT_HOST:-127.0.0.1}"
QDRANT_HTTP_PORT="${QDRANT_HTTP_PORT:-6333}"
# Internal TCP port for connectivity checks (may differ from display)
QDRANT_TCP_PORT="$QDRANT_HTTP_PORT"
if [[ -n "${QDRANT_URL:-}" ]]; then
  # Parse host and port from URL using python for reliability
  read -r QH QP < <(python3 - <<'PY'
import os
from urllib.parse import urlparse
u = os.environ.get('QDRANT_URL','').strip()
p = urlparse(u)
host = p.hostname or ''
if p.port:
    port = p.port
else:
    if (p.scheme or '').lower() == 'https':
        port = 443
    elif (p.scheme or '').lower() == 'http':
        port = 80
    else:
        port = 6333
print(host or '')
print(port or '')
PY
)
  if [[ -n "$QH" ]]; then QDRANT_HOST="$QH"; fi
  if [[ -n "$QP" ]]; then QDRANT_HTTP_PORT="$QP"; QDRANT_TCP_PORT="$QP"; fi
else
  # Sanitize QDRANT_HOST if provided with scheme and/or trailing slash
  if [[ -n "${QDRANT_HOST:-}" ]]; then
    QDRANT_HOST="${QDRANT_HOST#http://}"
    QDRANT_HOST="${QDRANT_HOST#https://}"
    QDRANT_HOST="${QDRANT_HOST%/}"
  fi
  # If QDRANT_PORT is explicitly set in env, prefer it for the TCP check
  if [[ -n "${QDRANT_PORT:-}" ]]; then
    QDRANT_HTTP_PORT="$QDRANT_PORT"
    QDRANT_TCP_PORT="$QDRANT_PORT"
  fi
fi

echo "[e2e] Using image: $IMAGE_NAME"
if [[ -n "${QDRANT_URL:-}" ]]; then
  echo "[e2e] Qdrant: ${QDRANT_URL}"
else
  echo "[e2e] RabbitMQ: ${RABBITMQ_HOST}:${RABBITMQ_PORT} | Qdrant: ${QDRANT_HOST}:${QDRANT_HTTP_PORT}"
fi

# 0) Build the Docker image from repo root to include shared utils
echo "[e2e] Building Docker image..."
if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
  docker build -t "$IMAGE_NAME" \
    -f "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/Dockerfile" \
    --build-arg SERVICE_DIR="video-etls/image/03_frames-to-embeddings" \
    "$REPO_ROOT"
else
  docker build -t "$IMAGE_NAME" \
    -f "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/Dockerfile" \
    --build-arg SERVICE_DIR="video-etls/image/03_frames-to-embeddings" \
    "$REPO_ROOT" >/dev/null
fi

# 1) Ensure RabbitMQ and Qdrant are up
echo "[e2e] Starting RabbitMQ (docker compose) if needed..."
if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
  docker compose -f "$REPO_ROOT/rabbit-mq/docker-compose.yml" up -d
else
  docker compose -f "$REPO_ROOT/rabbit-mq/docker-compose.yml" up -d >/dev/null
fi

# Start local Qdrant only if targeting localhost
if [[ "$QDRANT_HOST" == "127.0.0.1" || "$QDRANT_HOST" == "localhost" ]]; then
  echo "[e2e] Starting Qdrant (docker compose) if needed..."
  if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
    docker compose -f "$REPO_ROOT/qdrant/docker-compose.yml" up -d
  else
    docker compose -f "$REPO_ROOT/qdrant/docker-compose.yml" up -d >/dev/null
  fi
else
  if [[ -n "${QDRANT_URL:-}" ]]; then
    echo "[e2e] Skipping local Qdrant; using remote: ${QDRANT_URL}"
  else
    # Choose scheme for display only
    SCHEME_DISPLAY="${QDRANT_SCHEME:-}"
    if [[ -z "$SCHEME_DISPLAY" ]]; then
      if [[ "$QDRANT_HOST" == "localhost" || "$QDRANT_HOST" == "127.0.0.1" ]]; then
        SCHEME_DISPLAY="http"
      else
        SCHEME_DISPLAY="https"
      fi
    fi
    echo "[e2e] Skipping local Qdrant; using remote: ${SCHEME_DISPLAY}://${QDRANT_HOST}:${QDRANT_HTTP_PORT}"
  fi
fi

echo "[e2e] Waiting for RabbitMQ TCP $RABBITMQ_HOST:$RABBITMQ_PORT..."
for i in $(seq 1 30); do
  if (echo >"/dev/tcp/$RABBITMQ_HOST/$RABBITMQ_PORT") >/dev/null 2>&1; then
    echo "[e2e] RabbitMQ is reachable."
    break
  fi
  sleep 1
  if [[ $i -eq 30 ]]; then
    echo "[e2e] ERROR: RabbitMQ not reachable at $RABBITMQ_HOST:$RABBITMQ_PORT" >&2
    exit 1
  fi
done

if [[ -n "${QDRANT_URL:-}" ]]; then
  echo "[e2e] Waiting for Qdrant HTTP ${QDRANT_URL}..."
  for i in $(seq 1 60); do
    if [[ -n "${QDRANT_API_KEY:-}" ]]; then
      if curl -sS -o /dev/null --max-time 2 -H "api-key: ${QDRANT_API_KEY}" "${QDRANT_URL}"; then
        echo "[e2e] Qdrant is reachable."
        break
      fi
    else
      if curl -sS -o /dev/null --max-time 2 "${QDRANT_URL}"; then
        echo "[e2e] Qdrant is reachable."
        break
      fi
    fi
    sleep 1
    if [[ $i -eq 60 ]]; then
      echo "[e2e] ERROR: Qdrant not reachable at ${QDRANT_URL}" >&2
      exit 1
    fi
  done
else
  echo "[e2e] Waiting for Qdrant HTTP $QDRANT_HOST:$QDRANT_HTTP_PORT..."
  for i in $(seq 1 60); do
    if (echo >"/dev/tcp/$QDRANT_HOST/$QDRANT_TCP_PORT") >/dev/null 2>&1; then
      echo "[e2e] Qdrant is reachable."
      break
    fi
    sleep 1
    if [[ $i -eq 60 ]]; then
      echo "[e2e] ERROR: Qdrant not reachable at $QDRANT_HOST:$QDRANT_HTTP_PORT" >&2
      exit 1
    fi
  done
fi

# Enable verbose logging for subprocesses inside pytest
export DOCKER_TEST_VERBOSE=1

# 2) Prepare a smaller test set and seed frames to S3 for those videos
MSG_LIMIT="${E2E_MSG_LIMIT:-10}"
TMP_MSGS="/tmp/frames_to_embeddings_msgs.json"
python3 - "$TEST_MESSAGES_JSON" "$TMP_MSGS" "$MSG_LIMIT" <<'PY'
import json, sys
src = sys.argv[1]
dst = sys.argv[2]
limit = int(sys.argv[3])
with open(src,'r') as f:
    data = json.load(f)
if not isinstance(data, list):
    raise SystemExit('messages json must be a list')
out = data[:limit]
with open(dst,'w') as f:
    json.dump(out, f)
print(len(out))
PY
>/dev/null

# 3) Run pytest-driven E2E which will publish, consume, and verify
export TEST_MESSAGES_PATH="$TMP_MSGS"
pytest -vv "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/test/docker_e2e_test.py" -k e2e -s



