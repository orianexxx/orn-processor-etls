#!/usr/bin/env bash
# E2E test runner (Docker-only):
# - Builds image
# - Prepares S3 inputs (via AWS CLI and ffmpeg or Dockerized ffmpeg)
# - Publishes messages to RabbitMQ via HTTP API (curl)
# - Runs container once with --message-limit
# - Verifies outputs on S3
# - Cleans up test objects

set -euo pipefail

PROJECT_ROOT="$(dirname "$(readlink -f "$0")")"
cd "$PROJECT_ROOT"

# Requirements: jq, aws, curl, docker
for cmd in jq aws curl docker; do
  command -v "$cmd" > /dev/null 2>&1 || { echo "Required command missing: $cmd" >&2; exit 1; }
done

ENV_FILE="$PROJECT_ROOT/config/.env"
MSG_FILE="$PROJECT_ROOT/tests/test_messages.json"
IMAGE_TAG="video-cropper-etl:e2e"

[[ -f "$ENV_FILE" ]] || { echo "Missing config/.env" >&2; exit 1; }
[[ -f "$MSG_FILE" ]] || { echo "Missing tests/test_messages.json" >&2; exit 1; }

# Preserve any pre-exported overrides
PRE_RMQ_HOST=${RABBITMQ_HOST:-}
PRE_RMQ_PORT=${RABBITMQ_PORT:-}
PRE_RMQ_MGMT_PORT=${RABBITMQ_MGMT_PORT:-}
PRE_RMQ_USER=${RABBITMQ_USERNAME:-}
PRE_RMQ_PASS=${RABBITMQ_PASSWORD:-}
PRE_RMQ_VHOST=${RABBITMQ_VHOST:-}

# Load .env (simple key=value)
set -a
source "$ENV_FILE"
set +a

# Apply overrides if they were pre-set
[[ -n "$PRE_RMQ_HOST" ]] && RABBITMQ_HOST="$PRE_RMQ_HOST"
[[ -n "$PRE_RMQ_PORT" ]] && RABBITMQ_PORT="$PRE_RMQ_PORT"
[[ -n "$PRE_RMQ_MGMT_PORT" ]] && RABBITMQ_MGMT_PORT="$PRE_RMQ_MGMT_PORT"
[[ -n "$PRE_RMQ_USER" ]] && RABBITMQ_USERNAME="$PRE_RMQ_USER"
[[ -n "$PRE_RMQ_PASS" ]] && RABBITMQ_PASSWORD="$PRE_RMQ_PASS"
[[ -n "$PRE_RMQ_VHOST" ]] && RABBITMQ_VHOST="$PRE_RMQ_VHOST"

# If AWS_PROFILE is empty, unset it so AWS SDK/CLI uses static env keys
if [[ -z "${AWS_PROFILE:-}" ]]; then
  unset AWS_PROFILE
fi

# Validate required env
: "${S3_INPUT_BUCKET:?S3_INPUT_BUCKET not set in config/.env}"
: "${S3_OUTPUT_BUCKET:?S3_OUTPUT_BUCKET not set in config/.env}"
RABBITMQ_HOST=${RABBITMQ_HOST:-localhost}
RABBITMQ_PORT=${RABBITMQ_PORT:-5672}
RABBITMQ_MGMT_PORT=${RABBITMQ_MGMT_PORT:-15672}
RABBITMQ_USERNAME=${RABBITMQ_USERNAME:-guest}
RABBITMQ_PASSWORD=${RABBITMQ_PASSWORD:-guest}
RABBITMQ_VHOST_ENC="%2F"
if [[ -n "${RABBITMQ_VHOST:-}" && "$RABBITMQ_VHOST" != "/" ]]; then
  # URL-encode vhost if not '/'
  RABBITMQ_VHOST_ENC=$(printf %s "$RABBITMQ_VHOST" | jq -sRr @uri)
fi
QUEUE="${RABBITMQ_QUEUE:-video-cropper}"

COUNT=$(jq 'length' "$MSG_FILE")
[[ "$COUNT" -gt 0 ]] || { echo "No messages in $MSG_FILE" >&2; exit 1; }

echo "Messages to process: $COUNT"

# Create a small synthetic video using ffmpeg (host or dockerized)
make_video() {
  local out="$1"
  if command -v ffmpeg > /dev/null 2>&1; then
    ffmpeg -y -f lavfi -i color=c=red:size=200x150:rate=25:duration=2 -vf "format=yuv420p,pad=320:240:60:45:black" "$out" > /dev/null 2>&1
  else
    docker run --rm -v "$(dirname "$out"):/work" -w /work jrottenberg/ffmpeg:4.4-alpine \
      -y -f lavfi -i color=c=red:size=200x150:rate=25:duration=2 -vf "format=yuv420p,pad=320:240:60:45:black" "$(basename "$out")" > /dev/null 2>&1
  fi
}

# Prepare S3 inputs
TMP_DIR="$(mktemp -d -t vc_e2e_XXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

for row in $(jq -c '.[]' "$MSG_FILE"); do
  plat=$(jq -r '.platform' <<<"$row")
  code=$(jq -r '.code' <<<"$row")
  key="$plat/$code/video.mp4"
  mkdir -p "$TMP_DIR/$plat/$code"
  make_video "$TMP_DIR/$plat/$code/video.mp4"
  aws s3 cp "$TMP_DIR/$plat/$code/video.mp4" "s3://$S3_INPUT_BUCKET/$key" > /dev/null
  echo "Prepared input: s3://$S3_INPUT_BUCKET/$key"
done

# Build Docker image
echo "Building Docker image..."
docker build -t "$IMAGE_TAG" "$PROJECT_ROOT"

# Publish messages via RabbitMQ Management HTTP API
publish_msg() {
  local body="$1"
  local b64
  b64=$(printf '%s' "$body" | base64 -w0)
  local http_code
  http_code=$(curl -sS -o /dev/null -w "%{http_code}" -u "$RABBITMQ_USERNAME:$RABBITMQ_PASSWORD" \
    -H 'content-type: application/json' \
    -d "{\"properties\":{\"delivery_mode\":2,\"content_type\":\"application/json\"},\"routing_key\":\"$QUEUE\",\"payload\":\"$b64\",\"payload_encoding\":\"base64\"}" \
    "http://$RABBITMQ_HOST:$RABBITMQ_MGMT_PORT/api/exchanges/$RABBITMQ_VHOST_ENC/amq.default/publish")
  if [[ "$http_code" != "200" ]]; then
    echo "Failed to publish message via RabbitMQ HTTP API (HTTP $http_code)" >&2
    exit 1
  fi
}

for row in $(jq -c '.[]' "$MSG_FILE"); do
  plat=$(jq -r '.platform' <<<"$row")
  code=$(jq -r '.code' <<<"$row")
  key="$plat/$code/video.mp4"
  payload=$(jq -cn --arg v "${plat}_${code}" --arg k "$key" '{video_id:$v, input_s3_key:$k, job_id:"job_batch_1"}')
  publish_msg "$payload"
  echo "Published $payload"
done

# Run container once; main.py reads config from /app/config/.env
echo "Running container (Docker) for $COUNT message(s)..."
docker run --rm \
  --env-file "$ENV_FILE" \
  -v "$PROJECT_ROOT/../../utils/py:/app/utils/py:ro" \
  --network host \
  "$IMAGE_TAG" \
  python3 src/main.py --config /app/config/.env --message-limit "$COUNT"

# Verify outputs
missing=()
for row in $(jq -c '.[]' "$MSG_FILE"); do
  plat=$(jq -r '.platform' <<<"$row")
  code=$(jq -r '.code' <<<"$row")
  key="$plat/$code/video.mp4"
  if aws s3api head-object --bucket "$S3_OUTPUT_BUCKET" --key "$key" > /dev/null 2>&1; then
    echo "OK (cropped): s3://$S3_OUTPUT_BUCKET/$key"
  else
    missing+=("$key")
  fi
done

if (( ${#missing[@]} > 0 )); then
  echo "Missing outputs: ${missing[*]}" >&2
  exit 1
fi

# Cleanup test objects (skip if KEEP_OUTPUTS=1)
if [[ "${KEEP_OUTPUTS:-0}" != "1" ]]; then
  for row in $(jq -c '.[]' "$MSG_FILE"); do
    plat=$(jq -r '.platform' <<<"$row")
    code=$(jq -r '.code' <<<"$row")
    key="$plat/$code/video.mp4"
    aws s3 rm "s3://$S3_INPUT_BUCKET/$key" > /dev/null 2>&1 || true
    aws s3 rm "s3://$S3_OUTPUT_BUCKET/$key" > /dev/null 2>&1 || true
  done
else
  echo "KEEP_OUTPUTS=1 set; skipping cleanup of S3 objects"
fi

echo "\nE2E test completed successfully."

