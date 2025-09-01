## 01 – Video Cropper ETL

Message-driven ETL that downloads videos from S3, detects black borders with FFmpeg, crops them, and uploads results back to S3. It consumes messages from RabbitMQ. The container bundles FFmpeg and runs `python3 main.py`.

### Components

- Entry point: `main.py`
- Core processing: `src/border_crop.py`
- Service loop/orchestration: `src/service.py`
- Config loader: `config/config.py` (`ServiceConfig.from_env` / `AppConfig.from_env`)
- Shared clients: `video-etls/utils/py/clients/{rabbitmq_client.py,s3_client.py}`
- Docker image: `Dockerfile` (Poetry export used to install deps)

### Prerequisites

- Docker and Docker Compose
- AWS credentials with access to input/output buckets, or a compatible S3 endpoint
- Optional: `config/.env` for overrides (see below)

### One-command docker E2E test

This builds the image, brings up RabbitMQ (via the repo compose), publishes sample messages, runs the ETL with a message limit, and verifies S3 outputs.

```
bash test/test.sh
```

Defaults used by the test:

- Image tag: `orn-etl-video-cropper-py:latest`
- RabbitMQ: `guest@127.0.0.1:5672` (started from `rabbit-mq/docker-compose.yml`)
- S3: uses environment or `config/.env` if present. Output bucket defaults to `oriane-crops`.

Environment overrides for the test (optional):

```
IMAGE_NAME=... RABBITMQ_HOST=... RABBITMQ_PORT=... RABBITMQ_QUEUE=... VERIFY_RETRIES=... bash test/test.sh
```

Note: You must provide valid AWS access (env vars or `config/.env`) and ensure objects for each input key exist in the input bucket for the verification step to pass.

### Build the image manually

Build from the repository root (recommended) so shared utils are available in the image:

```
docker build \
  -t orn-etl-video-cropper-py:latest \
  -f video-etls/image/01_video-cropper/Dockerfile \
  --build-arg SERVICE_DIR=video-etls/image/01_video-cropper \
  .
```

### Run the service container manually

```
docker run --rm --network host \
  -w /app/video-etls/image/01_video-cropper \
  -v $(pwd)/config:/app/video-etls/image/01_video-cropper/config:ro \
  -e PYTHONPATH=/app/video-etls/image/01_video-cropper:/app:/app/utils/py \
  orn-etl-video-cropper-py:latest \
  python3 main.py --log-level INFO --message-limit 10
```

### Configuration (`config/.env`)

Create `config/.env` with the variables you need. Common ones:

```
# AWS / S3
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
# Optional S3-compatible endpoint
# S3_ENDPOINT_URL=http://minio.local:9000

# Buckets
S3_INPUT_BUCKET=oriane-contents
S3_OUTPUT_BUCKET=oriane-crops

# RabbitMQ
RABBITMQ_HOST=127.0.0.1
RABBITMQ_PORT=5672
RABBITMQ_VHOST=/
RABBITMQ_USERNAME=guest
RABBITMQ_PASSWORD=guest
RABBITMQ_QUEUE=video-processing

# Crop parameters (FFmpeg)
ORN_CROP_PROBES=5
ORN_CROP_CLIP_SECS=5
ORN_CROP_SAFE_MARGIN=4
ORN_CROP_DETECT_ARGS=24:16:0
ORN_CROP_ENCODER=libx264
ORN_CROP_PRESET=ultrafast
ORN_CROP_TUNE=film
ORN_CROP_CQ=23

# Logging
LOG_LEVEL=INFO
```

### S3 path rules

- Input: `<platform>/<code>/video.mp4` (legacy accepted as well; normalized internally)
- Allowed platforms: `youtube`, `vimeo`, `instagram`, `tiktok`, `facebook`, `twitter`, `custom`
- Codes must match `[a-zA-Z0-9_-]+` and be ≤ 100 chars
- Output: `<platform>/<code>/video.mp4`

### Test the image

```
bash test_image.sh
```

### Notes

- FFmpeg is included in the image.
- The container runs with `--network host` in tests to simplify RabbitMQ connectivity.
- `--message-limit` controls job-style termination; omit it to run continuously.
