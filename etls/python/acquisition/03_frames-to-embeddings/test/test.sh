#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "$SCRIPT_DIR/../../../../../")"
SERVICE_DIR_IN_IMG="/app/etls/03_frames-to-embeddings"
TEST_DIR_HOST="$SCRIPT_DIR"
TEST_MESSAGES_JSON="$TEST_DIR_HOST/test_messages.json"

# Image name
IMAGE_NAME="${IMAGE_NAME:-orn-etl-frames-to-embeddings-py:latest}"
export FRAMES_TO_EMBEDDINGS_IMAGE="$IMAGE_NAME"

# Optionally load service .env to export AWS and other vars to host env  
ENV_FILE="$REPO_ROOT/etls/python/acquisition/03_frames-to-embeddings/config/.env"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  echo "[e2e] Loaded env from $ENV_FILE"
fi

# CRITICAL: Check if we're in test mode (test_image.sh sets this flag)
TEST_MODE_FLAG_FILE="/tmp/orn-e2e-test-mode"
if [[ -f "$TEST_MODE_FLAG_FILE" ]]; then
  echo "[e2e] 🧪 TEST MODE DETECTED - FORCING local services (overriding .env)"
  
  # Force local Qdrant (override any .env settings)
  unset QDRANT_URL
  unset QDRANT_API_URL  
  unset QDRANT_API_KEY
  export QDRANT_HOST="127.0.0.1"
  export QDRANT_PORT="6333"
  export QDRANT_SCHEME="http"
  export QDRANT_HTTP_PORT="6333"
  export USE_LOCAL_QDRANT="true"
  
  # Force local RabbitMQ with correct credentials (override any .env settings)
  export RABBITMQ_HOST="localhost"
  export RABBITMQ_PORT="5672"
  export RABBITMQ_USERNAME="etl_e2e_user"
  export RABBITMQ_PASSWORD="etl_e2e_pass_123"
  export RABBITMQ_VHOST="/"
  
  echo "[e2e] ✅ Local services forced (test mode):"
  echo "[e2e]    - Qdrant: http://127.0.0.1:6333"
  echo "[e2e]    - RabbitMQ: localhost:5672 (user: $RABBITMQ_USERNAME)"
fi

# RabbitMQ connection
RABBITMQ_HOST="${RABBITMQ_HOST:-127.0.0.1}"
RABBITMQ_PORT="${RABBITMQ_PORT:-5672}"

# Qdrant connection (derive final QDRANT_URL if not provided)
QDRANT_HOST="${QDRANT_HOST:-127.0.0.1}"
QDRANT_HTTP_PORT="${QDRANT_HTTP_PORT:-}"
QDRANT_TCP_PORT="${QDRANT_TCP_PORT:-}"
QDRANT_SCHEME="${QDRANT_SCHEME:-}"

# Build QDRANT_URL if not explicitly provided
if [[ -z "${QDRANT_URL:-}" ]]; then
  # Sanitize host if it mistakenly includes a scheme
  if [[ -n "${QDRANT_HOST:-}" ]]; then
    QDRANT_HOST="${QDRANT_HOST#http://}"
    QDRANT_HOST="${QDRANT_HOST#https://}"
    QDRANT_HOST="${QDRANT_HOST%/}"
  fi

  # Determine scheme
  if [[ -n "${QDRANT_SCHEME:-}" ]]; then
    _scheme="$QDRANT_SCHEME"
  else
    if [[ "$QDRANT_HOST" == "localhost" || "$QDRANT_HOST" == "127.0.0.1" || -z "$QDRANT_HOST" ]]; then
      _scheme="http"
    else
      _scheme="https"
    fi
  fi

  # Determine port (explicit only)
  _explicit_port=""
  if [[ -n "${QDRANT_PORT:-}" ]]; then
    _explicit_port="$QDRANT_PORT"
  elif [[ -n "${QDRANT_HTTP_PORT:-}" ]]; then
    _explicit_port="$QDRANT_HTTP_PORT"
  fi

  # Construct URL: omit port for https unless explicitly provided
  if [[ -n "$_explicit_port" ]]; then
    QDRANT_URL="${_scheme}://${QDRANT_HOST}:${_explicit_port}"
    QDRANT_TCP_PORT="$_explicit_port"
  else
    QDRANT_URL="${_scheme}://${QDRANT_HOST}"
    # Choose a sensible TCP port for reachability checks only if needed
    if [[ "$_scheme" == "https" ]]; then
      QDRANT_TCP_PORT="443"
    else
      QDRANT_TCP_PORT="80"
    fi
  fi
fi

# Ensure QDRANT_URL is available to child processes
export QDRANT_URL

echo "[e2e] Using image: $IMAGE_NAME"
echo "[e2e] RabbitMQ: ${RABBITMQ_HOST}:${RABBITMQ_PORT} | Qdrant: ${QDRANT_URL:-http://127.0.0.1:6333}"

# 0) Build the Docker image from repo root to include shared utils
echo "[e2e] Building Docker image..."
if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
  docker build -t "$IMAGE_NAME" \
    -f "$REPO_ROOT/etls/python/acquisition/03_frames-to-embeddings/Dockerfile" \
    --build-arg SERVICE_DIR="etls/python/acquisition/03_frames-to-embeddings" \
    "$REPO_ROOT"
else
  docker build -t "$IMAGE_NAME" \
    -f "$REPO_ROOT/etls/python/acquisition/03_frames-to-embeddings/Dockerfile" \
    --build-arg SERVICE_DIR="etls/python/acquisition/03_frames-to-embeddings" \
    "$REPO_ROOT" >/dev/null
fi

# 1) Ensure RabbitMQ and Qdrant are up
echo "[e2e] Starting RabbitMQ (docker compose) if needed..."
if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
  docker compose -f "$REPO_ROOT/rabbitmq/docker-compose.yml" up -d
else
  docker compose -f "$REPO_ROOT/rabbitmq/docker-compose.yml" up -d >/dev/null
fi

echo "[e2e] Waiting for RabbitMQ container health..."
for i in $(seq 1 60); do
  status=$(docker inspect -f '{{.State.Health.Status}}' orn-rabbitmq 2>/dev/null || echo "")
  if [[ "$status" == "healthy" ]]; then
    echo "[e2e] RabbitMQ is healthy."
    break
  fi
  sleep 1
  if [[ $i -eq 60 ]]; then
    echo "[e2e] WARN: RabbitMQ not healthy after 60s; falling back to TCP check" >&2
  fi
done

# Start local Qdrant only if targeting localhost
_target_host="${QDRANT_HOST}"
if [[ -n "${QDRANT_URL:-}" ]]; then
  # Extract host from URL
  _target_host="$(QDRANT_URL="$QDRANT_URL" python3 - <<'PY'
import os
from urllib.parse import urlparse
u=os.environ.get('QDRANT_URL','')
p=urlparse(u)
print(p.hostname or '')
PY
)"
fi
if [[ "$_target_host" == "127.0.0.1" || "$_target_host" == "localhost" || -z "$_target_host" ]]; then
  echo "[e2e] Starting local Qdrant with collections setup..."
  if [[ "${DOCKER_TEST_VERBOSE:-0}" == "1" || "${DOCKER_TEST_VERBOSE:-}" =~ ^(true|yes)$ ]]; then
    cd "$REPO_ROOT/qdrant" && ./start.sh docker
  else
    cd "$REPO_ROOT/qdrant" && ./start.sh docker >/dev/null
  fi
  cd - >/dev/null  # Return to original directory
else
  echo "[e2e] Skipping local Qdrant; using remote: ${QDRANT_URL}"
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

# Preflight: if https with explicit port fails, retry without port (some gateways terminate on 443 only)
_preflight_flags=( -sS -o /dev/null --max-time 2 )
if [[ "${QDRANT_INSECURE:-0}" == "1" || "${QDRANT_INSECURE:-}" =~ ^(true|yes|on)$ ]]; then
  _preflight_flags=( -k "${_preflight_flags[@]}" )
fi
if [[ "${QDRANT_SCHEME:-}" == "https" && -n "${QDRANT_PORT:-}" ]]; then
  if ! curl "${_preflight_flags[@]}" "${QDRANT_URL}" >/dev/null 2>&1; then
    echo "[e2e] HTTPS preflight failed for ${QDRANT_URL}; retrying without explicit port..."
    unset QDRANT_PORT QDRANT_HTTP_PORT QDRANT_TCP_PORT
    QDRANT_URL="https://${QDRANT_HOST}"
  fi
fi

# If HTTP with explicit port fails and host is remote, try HTTPS without port (common ingress)
if [[ "${QDRANT_SCHEME:-}" == "http" && -n "${QDRANT_PORT:-}" && "${_target_host}" != "127.0.0.1" && "${_target_host}" != "localhost" ]]; then
  if ! curl "${_preflight_flags[@]}" "${QDRANT_URL}" >/dev/null 2>&1; then
    echo "[e2e] HTTP preflight failed for ${QDRANT_URL}; retrying with https and no port..."
    unset QDRANT_PORT QDRANT_HTTP_PORT QDRANT_TCP_PORT
    QDRANT_SCHEME="https"
    QDRANT_URL="https://${QDRANT_HOST}"
  fi
fi

# Qdrant reachability with timeout (default 15s)
QDRANT_TIMEOUT="${QDRANT_TIMEOUT:-15}"
CURL_MAX_TIME="${CURL_MAX_TIME:-3}"
echo "[e2e] Waiting for Qdrant HTTP ${QDRANT_URL} (timeout ${QDRANT_TIMEOUT}s)..."
_start_ts=$(date +%s)
_curl_flags=( -sS -o /dev/null --max-time "$CURL_MAX_TIME" )
if [[ "${QDRANT_INSECURE:-0}" == "1" || "${QDRANT_INSECURE:-}" =~ ^(true|yes|on)$ ]]; then
  _curl_flags=( -k "${_curl_flags[@]}" )
fi
while true; do
  if [[ -n "${QDRANT_API_KEY:-}" ]]; then
    if curl "${_curl_flags[@]}" -H "api-key: ${QDRANT_API_KEY}" "${QDRANT_URL}"; then
      echo "[e2e] Qdrant is reachable."
      break
    fi
  else
    if curl "${_curl_flags[@]}" "${QDRANT_URL}"; then
      echo "[e2e] Qdrant is reachable."
      break
    fi
  fi
  _now=$(date +%s)
  _elapsed=$((_now - _start_ts))
  if [[ $_elapsed -ge $QDRANT_TIMEOUT ]]; then
    echo "[e2e] ERROR: Qdrant not reachable at ${QDRANT_URL} within ${QDRANT_TIMEOUT}s" >&2
    exit 1
  fi
  sleep 1
done

# ========================================================================
# Setup local Qdrant with production collections (isolated for testing)
# ========================================================================
echo "[e2e] 🔍 Setting up local Qdrant with production collections..."

# Use production collection names in isolated local environment
echo "[e2e] 📊 Using production collection schema:"
echo "[e2e]   - QDRANT_FRAMES_COLLECTION=${QDRANT_FRAMES_COLLECTION:-watched_frames}"
echo "[e2e]   - QDRANT_VIDEO_COLLECTION=${QDRANT_VIDEO_COLLECTION:-watched_videos}"
export EMBEDDING_DIMENSION="${EMBEDDING_DIMENSION:-512}"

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
pytest -vv "$REPO_ROOT/etls/python/acquisition/03_frames-to-embeddings/test/docker_e2e_test.py" -k e2e -s



