#!/usr/bin/env bash

set -euo pipefail

# End-to-end runner for 01 -> 02 -> 03 ETLs using local RabbitMQ.
# - Starts RabbitMQ via docker compose
# - Builds 3 ETL images
# - Starts all 3 ETLs concurrently (network host)
# - Publishes messages from _test/test_messages.json to the first queue
# - Streams logs until all ETLs finish

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "$SCRIPT_DIR/../../..")"
MESSAGES_PATH="$SCRIPT_DIR/test_messages.json"
LIMIT="${LIMIT:-3}"

# Image tags
IMG_ETL01="orn-etl-video-cropper-py:latest"
IMG_ETL02="orn-etl-video-to-frames-py:latest"
IMG_ETL03="orn-etl-frames-to-embeddings-py:latest"

# Service workdirs inside images
WD_ETL01="/app/video-etls/image/01_video-cropper"
WD_ETL02="/app/video-etls/image/02_video-to-frames"
WD_ETL03="/app/video-etls/image/03_frames-to-embeddings"

# RabbitMQ connection
RABBITMQ_HOST="${RABBITMQ_HOST:-127.0.0.1}"
RABBITMQ_PORT="${RABBITMQ_PORT:-5672}"
RABBITMQ_VHOST="${RABBITMQ_VHOST:-/}"
RABBITMQ_USERNAME="${RABBITMQ_USERNAME:-guest}"
RABBITMQ_PASSWORD="${RABBITMQ_PASSWORD:-guest}"

# Queues
Q1="${Q1:-video-cropper}"
Q2="${Q2:-video-to-frames}"
Q3="${Q3:-frames-to-embeddings}"

log() { echo -e "[e2e] $*"; }

require() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Error: '$1' not found in PATH" >&2
    exit 1
  fi
}

count_messages() {
  python3 - "$MESSAGES_PATH" <<'PY'
import json, sys
with open(sys.argv[1], 'r') as f:
    data = json.load(f)
print(len(data) if isinstance(data, list) else 0)
PY
}

create_queues() {
  local host="$1" port="$2" vhost="$3" user="$4" pass="$5"
  docker run --rm --network host \
    -e RMQ_HOST="$host" -e RMQ_PORT="$port" -e RMQ_VHOST="$vhost" -e RMQ_USER="$user" -e RMQ_PASS="$pass" -e RMQ_QUEUES="$Q1,$Q2,$Q3" \
    python:3.11-slim bash -lc "pip install --no-cache-dir pika >/dev/null 2>&1 && python - <<'PY'
import pika, os
host=os.environ['RMQ_HOST']
port=int(os.environ['RMQ_PORT'])
vhost=os.environ['RMQ_VHOST']
user=os.environ['RMQ_USER']
pwd=os.environ['RMQ_PASS']
qs=os.environ['RMQ_QUEUES'].split(',')
params=pika.ConnectionParameters(host=host, port=port, virtual_host=vhost, credentials=pika.PlainCredentials(user,pwd))
conn=pika.BlockingConnection(params)
ch=conn.channel()
for q in qs:
    ch.queue_declare(queue=q, durable=True)
conn.close()
print('declared', qs)
PY" >/dev/null
}

main() {
  require docker

  if [[ ! -f "$MESSAGES_PATH" ]]; then
    echo "Error: messages file not found: $MESSAGES_PATH" >&2
    exit 1
  fi

  local MSGS
  MSGS="$(count_messages)"
  if [[ -z "$MSGS" || "$MSGS" == "0" ]]; then
    echo "Error: no messages in $MESSAGES_PATH" >&2
    exit 1
  fi
  # Use only the first LIMIT messages to keep test lightweight
  if (( LIMIT > 0 && LIMIT < MSGS )); then
    MSGS="$LIMIT"
  fi
  log "Messages to process: $MSGS (from $MESSAGES_PATH)"
  # Prepare a temp messages file with first MSGS entries
  TMPMSGS="$(mktemp)"
  python3 - "$MESSAGES_PATH" "$MSGS" "$TMPMSGS" <<'PY'
import json, sys
data=json.load(open(sys.argv[1]))
n=int(sys.argv[2])
json.dump(data[:n], open(sys.argv[3],'w'))
PY

  # 0) Start Qdrant (vector DB) locally
  log "Starting Qdrant..."
  docker compose -f "$REPO_ROOT/qdrant/docker-compose.yml" up -d >/dev/null

  # 1) Start RabbitMQ
  log "Starting RabbitMQ..."
  docker compose -f "$REPO_ROOT/rabbit-mq/docker-compose.yml" up -d >/dev/null
  log "Waiting for RabbitMQ at $RABBITMQ_HOST:$RABBITMQ_PORT ..."
  for i in $(seq 1 40); do
    if (echo >/dev/tcp/$RABBITMQ_HOST/$RABBITMQ_PORT) >/dev/null 2>&1; then
      break
    fi
    sleep 1
    [[ $i -eq 40 ]] && { echo "Error: RabbitMQ not reachable" >&2; exit 1; }
  done

  # 2) Ensure queues exist (declare durable)
  log "Declaring queues: $Q1, $Q2, $Q3"
  create_queues "$RABBITMQ_HOST" "$RABBITMQ_PORT" "$RABBITMQ_VHOST" "$RABBITMQ_USERNAME" "$RABBITMQ_PASSWORD"

  # Note: S3 buckets/credentials are expected to be provided via each ETL's config/.env
  # No local S3 (MinIO) is started here.

  # 3) Build images
  log "Building ETL images..."
  docker build -t "$IMG_ETL01" -f "$REPO_ROOT/video-etls/image/01_video-cropper/Dockerfile" \
    --build-arg SERVICE_DIR="video-etls/image/01_video-cropper" "$REPO_ROOT" >/dev/null
  docker build -t "$IMG_ETL02" -f "$REPO_ROOT/video-etls/image/02_video-to-frames/Dockerfile" \
    --build-arg SERVICE_DIR="video-etls/image/02_video-to-frames" "$REPO_ROOT" >/dev/null
  docker build -t "$IMG_ETL03" -f "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/Dockerfile" \
    --build-arg SERVICE_DIR="video-etls/image/03_frames-to-embeddings" "$REPO_ROOT" >/dev/null

  # 4) Start ETLs concurrently
  log "Starting ETL containers..."
  docker rm -f etl01 etl02 etl03 >/dev/null 2>&1 || true

  docker run -d --name etl01 --network host \
    --env-file "$REPO_ROOT/video-etls/image/01_video-cropper/config/.env" \
    -w "$WD_ETL01" \
    -e PYTHONPATH="$WD_ETL01:/app:/app/utils/py" \
    -e RABBITMQ_HOST="$RABBITMQ_HOST" -e RABBITMQ_PORT="$RABBITMQ_PORT" -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
    -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
    -e RABBITMQ_QUEUE="$Q1" -e RABBITMQ_NEXT_QUEUE="$Q2" -e DLQ_ENABLED=false \
    -e JOB_MESSAGE_LIMIT="$MSGS" \
    -v "$REPO_ROOT/video-etls/image/01_video-cropper/config:$WD_ETL01/config:ro" \
    "$IMG_ETL01" python3 main.py --log-level INFO --message-limit "$MSGS" >/dev/null

  docker run -d --name etl02 --network host \
    --env-file "$REPO_ROOT/video-etls/image/02_video-to-frames/config/.env" \
    -w "$WD_ETL02" \
    -e PYTHONPATH="$WD_ETL02:/app:/app/utils/py" \
    -e RABBITMQ_HOST="$RABBITMQ_HOST" -e RABBITMQ_PORT="$RABBITMQ_PORT" -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
    -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
    -e RABBITMQ_QUEUE="$Q2" -e RABBITMQ_NEXT_QUEUE="$Q3" -e DLQ_ENABLED=false \
    -e JOB_MESSAGE_LIMIT="$MSGS" \
    -v "$REPO_ROOT/video-etls/image/02_video-to-frames/config:$WD_ETL02/config:ro" \
    "$IMG_ETL02" python3 main.py --log-level INFO --message-limit "$MSGS" >/dev/null

  docker run -d --name etl03 --network host \
    --env-file "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/config/.env" \
    -w "$WD_ETL03" \
    -e PYTHONPATH="$WD_ETL03:/app:/app/utils/py" \
    -e RABBITMQ_HOST="$RABBITMQ_HOST" -e RABBITMQ_PORT="$RABBITMQ_PORT" -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
    -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
    -e RABBITMQ_QUEUE="$Q3" \
    -e JOB_MESSAGE_LIMIT="$MSGS" -e EXIT_ON_IDLE=1 \
    -v "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/config:$WD_ETL03/config:ro" \
    "$IMG_ETL03" python3 main.py >/dev/null

  # 5) Publish messages to first queue
  log "Publishing messages to $Q1 ..."

  docker run --rm --network host \
    -w "$WD_ETL01" \
    -e PYTHONPATH="$WD_ETL01:/app:/app/utils/py" \
    -e RABBITMQ_HOST="$RABBITMQ_HOST" -e RABBITMQ_PORT="$RABBITMQ_PORT" -e RABBITMQ_VHOST="$RABBITMQ_VHOST" \
    -e RABBITMQ_USERNAME="$RABBITMQ_USERNAME" -e RABBITMQ_PASSWORD="$RABBITMQ_PASSWORD" \
    -e RABBITMQ_QUEUE="$Q1" \
    -v "$TMPMSGS:/data/test_messages.json:ro" \
    "$IMG_ETL01" python3 test/docker_e2e_publish.py /data/test_messages.json | tee /dev/stderr | tail -n1 >/tmp/published_count.txt

  PUBLISHED_COUNT=$(cat /tmp/published_count.txt || echo 0)
  log "Published: $PUBLISHED_COUNT"

  # 6) Stream logs until all ETLs exit
  log "Tailing logs (Ctrl+C to stop)..."
  docker logs -f etl01 &
  PID_LOG1=$!
  docker logs -f etl02 &
  PID_LOG2=$!
  docker logs -f etl03 &
  PID_LOG3=$!

  # Wait for ETLs to finish
  docker wait etl01 >/dev/null
  docker wait etl02 >/dev/null
  docker wait etl03 >/dev/null

  # Stop tailers
  kill "$PID_LOG1" "$PID_LOG2" "$PID_LOG3" >/dev/null 2>&1 || true

  log "All ETLs finished. Fetching final logs..."
  docker logs etl01 | tail -n 50 || true
  docker logs etl02 | tail -n 50 || true
  docker logs etl03 | tail -n 50 || true

  log "Done. Containers kept for inspection: etl01, etl02, etl03"
}

main "$@"

