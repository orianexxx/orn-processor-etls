# Video to Frames ETL Service

Automated frame extraction with optional deduplication for the Oriane platform. Message-driven service that downloads cropped videos from S3 and uploads PNG frames back to S3, ready for embeddings.

## Overview

- Consumes messages from RabbitMQ queue: `video-to-frames-queue`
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

All via `config/.env` (see `.env.sample`):
- RABBITMQ_HOST, RABBITMQ_PORT, RABBITMQ_USERNAME, RABBITMQ_PASSWORD
- RABBITMQ_QUEUE=video-to-frames-queue
- AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_INPUT_BUCKET=oriane-crops, S3_OUTPUT_BUCKET=oriane-frames
- MIN_FRAMES, SCENE_THRESH, TOLERANCE, SOLID_MIN_DIM, SOLID_STD_THRESH
- ENABLE_DEDUP=1|0
- HEALTH_CHECK_PORT (default 8081), METRICS_ENABLED (reserved)

## Running (Docker)

- Copy `.env.sample` to `config/.env` and fill RabbitMQ + S3 settings
- Build & run:
  docker compose -f docker/docker-compose.yml up --build
- Health check endpoint in container: GET http://localhost:8081/health

## Processing Flow

1) Consume message from RabbitMQ
2) Validate/resolve platform & code
3) Download `video.mp4` from `oriane-crops`
4) Extract scene frames, filter non-informative frames, save PNGs
5) Optional deduplication
6) Upload frames to `oriane-frames`

## Notes
- Uses shared `utils/py/clients` for RabbitMQ and S3
- Keep config minimal and dependencies light (no GPU requirements)
