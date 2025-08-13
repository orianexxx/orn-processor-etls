#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "$SCRIPT_DIR/../../../..")"
SERVICE_DIR_IN_IMG="/app/video-etls/image/02_video-to-frames"
TEST_DIR_HOST="$SCRIPT_DIR"
TEST_MESSAGES_JSON="$TEST_DIR_HOST/test_messages.json"
IMAGE_NAME="${IMAGE_NAME:-orn-etl-video-to-frames-py:latest}"

# RabbitMQ connection (can be overridden)
RABBITMQ_HOST="${RABBITMQ_HOST:-127.0.0.1}"
RABBITMQ_PORT="${RABBITMQ_PORT:-5672}"
RABBITMQ_VHOST="${RABBITMQ_VHOST:-/}"
RABBITMQ_USERNAME="${RABBITMQ_USERNAME:-guest}"
RABBITMQ_PASSWORD="${RABBITMQ_PASSWORD:-guest}"
RABBITMQ_QUEUE="${RABBITMQ_QUEUE:-video-to-frames}"

# Verification retries
VERIFY_RETRIES="${VERIFY_RETRIES:-10}"
VERIFY_RETRY_DELAY_SECS="${VERIFY_RETRY_DELAY_SECS:-2}"

echo "[e2e] Using image: $IMAGE_NAME"
echo "[e2e] RabbitMQ: $RABBITMQ_USERNAME@$RABBITMQ_HOST:$RABBITMQ_PORT vhost=$RABBITMQ_VHOST queue=$RABBITMQ_QUEUE"

# 0) Build the Docker image (always rebuild to ensure latest)
echo "[e2e] Building Docker image..."
docker build -t "$IMAGE_NAME" \
  -f "$REPO_ROOT/video-etls/image/02_video-to-frames/Dockerfile" \
  --build-arg SERVICE_DIR="video-etls/image/02_video-to-frames" \
  "$REPO_ROOT" >/dev/null

# 1) Ensure RabbitMQ is up
echo "[e2e] Starting RabbitMQ (docker compose) if needed..."
docker compose -f "$REPO_ROOT/rabbit-mq/docker-compose.yml" up -d >/dev/null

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

# 2) Seed one sample input into S3 so the pipeline can run end-to-end
echo "[e2e] Seeding sample input to S3 (if missing)..."
docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils/py" \
  -e DLQ_ENABLED=false \
  -v "$REPO_ROOT/video-etls/image/02_video-to-frames/config:$SERVICE_DIR_IN_IMG/config:ro" \
  "$IMAGE_NAME" sh -c '
    python3 - "$@" <<"PY"
import os, sys, subprocess
from pathlib import Path
import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv("config/.env")
platform = (os.getenv("SEED_PLATFORM") or "instagram").strip().lower()
code = (os.getenv("SEED_CODE") or "DE-Uni9NBnL").strip()
region = os.getenv("S3_REGION") or os.getenv("AWS_REGION") or "us-east-1"
endpoint = os.getenv("S3_ENDPOINT_URL") or os.getenv("AWS_ENDPOINT_URL_S3") or os.getenv("AWS_S3_ENDPOINT_URL") or os.getenv("AWS_S3_ENDPOINT")
input_bucket = os.getenv("S3_INPUT_BUCKET", "oriane-crops")

kwargs = {"region_name": region}
if endpoint:
    kwargs["endpoint_url"] = endpoint
if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
    kwargs["aws_access_key_id"] = os.getenv("AWS_ACCESS_KEY_ID")
    kwargs["aws_secret_access_key"] = os.getenv("AWS_SECRET_ACCESS_KEY")
s3 = boto3.client("s3", **kwargs)

key = f"{platform}/{code}/video.mp4"
try:
    s3.head_object(Bucket=input_bucket, Key=key)
    print(f"[e2e] Seed exists: s3://{input_bucket}/{key}")
    sys.exit(0)
except ClientError:
    pass

print("[e2e] Generating sample mp4 via ffmpeg...")
subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-t", "3", "-pix_fmt", "yuv420p", "/tmp/seed_input.mp4"], check=True)
print(f"[e2e] Uploading to s3://{input_bucket}/{key}...")
s3.upload_file("/tmp/seed_input.mp4", input_bucket, key)
print("[e2e] Seed upload complete")
PY
  ' || true

# 3) Publish messages (limit to first message to keep test fast)
echo "[e2e] Publishing messages from $TEST_MESSAGES_JSON ..."
PUBLISHED_COUNT=$(docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils/py" \
  -e DLQ_ENABLED=false \
  -e RABBITMQ_HOST="$RABBITMQ_HOST" \
  -e RABBITMQ_PORT="$RABBITMQ_PORT" \
  -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
  -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" \
  -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
  -e RABBITMQ_QUEUE="$RABBITMQ_QUEUE" \
  -v "$REPO_ROOT/video-etls/image/02_video-to-frames/config:$SERVICE_DIR_IN_IMG/config:ro" \
  -v "$TEST_DIR_HOST:/data:ro" \
  "$IMAGE_NAME" sh -c 'python3 -c "import json; from pathlib import Path; p=Path(\"/data/test_messages.json\"); items=json.loads(p.read_text()); Path(\"/tmp/msgs.json\").write_text(json.dumps([items[0]]))" && python3 test/docker_e2e_publish.py /tmp/msgs.json')

echo "[e2e] Published count: $PUBLISHED_COUNT"
if [[ -z "$PUBLISHED_COUNT" || "$PUBLISHED_COUNT" -le 0 ]]; then
  echo "[e2e] ERROR: No messages published" >&2
  exit 1
fi

# 4) Run ETL container to consume exactly N messages
echo "[e2e] Running ETL container to consume $PUBLISHED_COUNT messages..."
docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils/py" \
  -e DLQ_ENABLED=false \
  -e RABBITMQ_HOST="$RABBITMQ_HOST" \
  -e RABBITMQ_PORT="$RABBITMQ_PORT" \
  -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
  -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" \
  -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
  -e RABBITMQ_QUEUE="$RABBITMQ_QUEUE" \
  -v "$REPO_ROOT/video-etls/image/02_video-to-frames/config:$SERVICE_DIR_IN_IMG/config:ro" \
  "$IMAGE_NAME" python3 main.py --log-level INFO --message-limit "$PUBLISHED_COUNT"

# 5) Verify outputs exist in S3
echo "[e2e] Verifying frames in S3 (retries=$VERIFY_RETRIES, delay=${VERIFY_RETRY_DELAY_SECS}s)..."
VERIFIED_COUNT=$(docker run --rm --network host \
  -w "$SERVICE_DIR_IN_IMG" \
  -e PYTHONPATH="$SERVICE_DIR_IN_IMG:/app:/app/utils/py" \
  -e VERIFY_RETRIES="$VERIFY_RETRIES" \
  -e VERIFY_RETRY_DELAY_SECS="$VERIFY_RETRY_DELAY_SECS" \
  -v "$REPO_ROOT/video-etls/image/02_video-to-frames/config:$SERVICE_DIR_IN_IMG/config:ro" \
  -v "$TEST_DIR_HOST:/data:ro" \
  "$IMAGE_NAME" python3 test/docker_e2e_verify.py /data/test_messages.json)

echo "[e2e] Verified count: $VERIFIED_COUNT"
if [[ "$VERIFIED_COUNT" != "$PUBLISHED_COUNT" ]]; then
  echo "[e2e] ERROR: Verified $VERIFIED_COUNT outputs != published $PUBLISHED_COUNT" >&2
  exit 2
fi

echo "[e2e] SUCCESS: Processed and verified $VERIFIED_COUNT/$PUBLISHED_COUNT messages."


