# Video to Frames ETL Service

Automated frame extraction with optional deduplication for the Oriane platform. Message-driven service that downloads cropped videos from S3 and uploads PNG frames back to S3, ready for embeddings.

## Overview

- Consumes messages from RabbitMQ queue: `video-to-frames`
- Downloads from: `oriane-crops/<platform>/<code>/video.mp4`
- Extracts representative frames via ffmpeg scene detection + light heuristics
- Optionally deduplicates frames (perceptual hash)
- Uploads to: `oriane-frames/<platform>/<code>/<frame>_<second.float2>.png`

## S3 Path Structure

- Input key: `<platform>/<code>/video.mp4` in bucket `oriane-crops`
- Output key: `<platform>/<code>/<seq>_<second.float2>.png` in bucket `oriane-frames`

Valid platforms: youtube, vimeo, instagram, tiktok, facebook, twitter, custom
Code format: `[a-zA-Z0-9_-]+` up to 100 chars
Path traversal is prevented (`..`, `/`, `\` rejected in components)

## Message Format (simple)

Input message example:
{
"platform": "instagram",
"code": "C_2tlNVJHjo"
}

Resolution rules:

- Platform and code are required and validated.

## Configuration

All via `config/.env` (see `config/example.env` or `config/.env.sample`):

- RABBITMQ_HOST, RABBITMQ_PORT, RABBITMQ_USERNAME, RABBITMQ_PASSWORD
- RABBITMQ_QUEUE=video-to-frames
- AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_INPUT_BUCKET=oriane-crops, S3_OUTPUT_BUCKET=oriane-frames
- MIN_FRAMES, SCENE_THRESH, TOLERANCE, SOLID_MIN_DIM, SOLID_STD_THRESH
- ENABLE_DEDUP=1|0
- HEALTH_CHECK_PORT (default 8081), METRICS_ENABLED (reserved)

## Running (Docker)

- Copy `config/example.env` (or `.env.sample`) to `config/.env` and fill RabbitMQ + S3 settings
- Build & run with compose:
  docker compose -f docker/docker-compose.yml up --build
- Health check endpoint in container: GET http://localhost:8081/health

### Manual build/run

Build from repository root to include shared utils:

```
docker build \
  -t orn-etl-video-to-frames-py:latest \
  -f video-etls/image/02_video-to-frames/docker/Dockerfile \
  --build-arg SERVICE_DIR=video-etls/image/02_video-to-frames \
  .
```

Run the service container:

```
docker run --rm --network host \
  -w /app/video-etls/image/02_video-to-frames \
  -v $(pwd)/video-etls/image/02_video-to-frames/config:/app/video-etls/image/02_video-to-frames/config:ro \
  -e PYTHONPATH=/app/video-etls/image/02_video-to-frames:/app:/app/utils \
  orn-etl-video-to-frames-py:latest \
  python3 main.py --log-level INFO --message-limit 10
```

## Processing Flow

1. Consume message from RabbitMQ
2. Validate/resolve platform & code
3. Download `video.mp4` from `oriane-crops`
4. Extract scene frames, filter non-informative frames, save PNGs
5. Optional deduplication
6. Upload frames to `oriane-frames`

## Notes

- Uses shared `utils/clients` for RabbitMQ and S3
- Keep config minimal and dependencies light (no GPU requirements)

### Configuration

```bash
cp config/.env.sample config/.env
```

Default parameters:

```bash
ORN_FRAME_MAX_CPU_WORKERS=1
ORN_FRAME_MAX_GPU_WORKERS=1
ORN_FRAME_SCENE_THRESH=0.12
ORN_FRAME_MIN_FRAMES=3
ORN_FRAME_TOLERANCE=5
ORN_FRAME_EDGE_THRESH=10
ORN_FRAME_DHASH_SIZE=8
ORN_FRAME_SOLID_STD=5.0
ORN_FRAME_SOLID_MIN_DIM=10
```
