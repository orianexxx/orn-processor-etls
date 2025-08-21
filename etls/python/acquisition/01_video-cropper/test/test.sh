#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
if command -v git >/dev/null 2>&1 && git -C "$SCRIPT_DIR" rev-parse --show-toplevel >/dev/null 2>&1; then
  REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel)"
else
  REPO_ROOT="$(readlink -f "$SCRIPT_DIR/../../../../..")"
fi
SERVICE_DIR_IN_IMG="/app/etls/python/acquisition/01_video-cropper"
TEST_DIR_HOST="$SCRIPT_DIR"
TEST_MESSAGES_JSON="$TEST_DIR_HOST/test_messages.json"
IMAGE_NAME="${IMAGE_NAME:-orn-etl-video-cropper-py:latest}"

# RabbitMQ connection (can be overridden)
RABBITMQ_HOST="${RABBITMQ_HOST:-127.0.0.1}"
RABBITMQ_PORT="${RABBITMQ_PORT:-5672}"
RABBITMQ_VHOST="${RABBITMQ_VHOST:-/}"
RABBITMQ_USERNAME="${RABBITMQ_USERNAME:-etl_e2e_user}"
RABBITMQ_PASSWORD="${RABBITMQ_PASSWORD:-etl_e2e_pass_123}"
RABBITMQ_QUEUE="${RABBITMQ_QUEUE:-video-cropper.q}"

# Verification retries
VERIFY_RETRIES="${VERIFY_RETRIES:-10}"
VERIFY_RETRY_DELAY_SECS="${VERIFY_RETRY_DELAY_SECS:-2}"

echo "[e2e] Using image: $IMAGE_NAME"
echo "[e2e] RabbitMQ: $RABBITMQ_USERNAME@$RABBITMQ_HOST:$RABBITMQ_PORT vhost=$RABBITMQ_VHOST queue=$RABBITMQ_QUEUE"

# 0) Build the Docker image (always rebuild to ensure latest)
echo "[e2e] Building Docker image..."
docker build -t "$IMAGE_NAME" \
  -f "$REPO_ROOT/etls/python/acquisition/01_video-cropper/Dockerfile" \
  --build-arg SERVICE_DIR="etls/python/acquisition/01_video-cropper" \
  "$REPO_ROOT" >/dev/null

# 1) Ensure RabbitMQ is up
echo "[e2e] Starting RabbitMQ (docker compose) if needed..."
docker compose -f "$REPO_ROOT/rabbitmq/docker-compose.yml" up -d >/dev/null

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

# 2) Publish messages (count printed by script)
echo "[e2e] Publishing messages from $TEST_MESSAGES_JSON ..."
PUBLISHED_COUNT=$(docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils" \
  -e RABBITMQ_HOST="$RABBITMQ_HOST" \
  -e RABBITMQ_PORT="$RABBITMQ_PORT" \
  -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
  -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" \
  -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
  -e RABBITMQ_QUEUE="$RABBITMQ_QUEUE" \
  -v "$REPO_ROOT/etls/python/acquisition/01_video-cropper/config:$SERVICE_DIR_IN_IMG/config:ro" \
  -v "$TEST_DIR_HOST:/data:ro" \
  "$IMAGE_NAME" python3 test/docker_e2e_publish.py /data/test_messages.json)

echo "[e2e] Published count: $PUBLISHED_COUNT"
if [[ -z "$PUBLISHED_COUNT" || "$PUBLISHED_COUNT" -le 0 ]]; then
  echo "[e2e] ERROR: No messages published" >&2
  exit 1
fi

# 3) Run ETL container to consume exactly N messages
echo "[e2e] Running ETL container to consume $PUBLISHED_COUNT messages..."
# Use .env file configuration, override queue name and message limit for E2E test
docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils" \
  -e RABBITMQ_QUEUE_NAME="$RABBITMQ_QUEUE" \
  -v "$REPO_ROOT/etls/python/acquisition/01_video-cropper/config:$SERVICE_DIR_IN_IMG/config:ro" \
  "$IMAGE_NAME" python3 src/main.py --log-level INFO --message-limit "$PUBLISHED_COUNT"

# 4) Verify outputs exist in S3
echo "[e2e] Verifying outputs in S3 (retries=$VERIFY_RETRIES, delay=${VERIFY_RETRY_DELAY_SECS}s)..."
VERIFIED_COUNT=$(docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils" \
  -e VERIFY_RETRIES="$VERIFY_RETRIES" \
  -e VERIFY_RETRY_DELAY_SECS="$VERIFY_RETRY_DELAY_SECS" \
  -v "$REPO_ROOT/etls/python/acquisition/01_video-cropper/config:$SERVICE_DIR_IN_IMG/config:ro" \
  -v "$TEST_DIR_HOST:/data:ro" \
  "$IMAGE_NAME" python3 test/docker_e2e_verify.py /data/test_messages.json)

echo "[e2e] Verified count: $VERIFIED_COUNT"
if [[ "$VERIFIED_COUNT" != "$PUBLISHED_COUNT" ]]; then
  echo "[e2e] ERROR: Verified $VERIFIED_COUNT outputs != published $PUBLISHED_COUNT" >&2
  exit 2
fi

echo "[e2e] SUCCESS: Processed and verified $VERIFIED_COUNT/$PUBLISHED_COUNT messages."


