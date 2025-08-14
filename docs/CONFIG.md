# Configuration reference

Consolidated environment variables used across ETLs and supporting services. See each service’s `config/.env.sample` (or README) for additional details.

## Common (all ETLs)

- RabbitMQ
  - `RABBITMQ_HOST` (default: `localhost`)
  - `RABBITMQ_PORT` (default: `5672`)
  - `RABBITMQ_VHOST` (default: `/`)
  - `RABBITMQ_USERNAME` (default: `guest`)
  - `RABBITMQ_PASSWORD` (default: `guest`)
  - `RABBITMQ_QUEUE` (per‑ETL default varies)
  - `RABBITMQ_NEXT_QUEUE` (ETL 01 → 02, ETL 02 → 03)
- DLQ & retries
  - `DLQ_ENABLED` (default: `true` or service‑specific)
  - `DLQ_QUEUE_NAME` (default: `<queue>.dlq`)
  - `DLQ_EXCHANGE` (recommend `<queue>.dlx`)
  - `MAX_RETRIES` (default: `0` disables app‑level retries)
  - `RETRY_BACKOFF_BASE`, `RETRY_BACKOFF_MULTIPLIER`, `RETRY_BACKOFF_MAX`
- AWS/S3
  - `AWS_REGION` (default: `us-east-1`)
  - `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
  - S3 endpoints (any of): `S3_ENDPOINT_URL`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_ENDPOINT`, `AWS_ENDPOINT_URL_S3`
- Runtime & health
  - `JOB_MESSAGE_LIMIT` (default varies; commonly `100`)
  - `HEALTH_CHECK_PORT` (01: 8080, 02/03: 8081 by default)
  - `LOG_LEVEL` (default: `INFO`)
  - `TMP_DIR`

## ETL 01 – Video Cropper (`etls/01_video-cropper`)

- S3 buckets
  - `S3_INPUT_BUCKET` (default: `oriane-contents`)
  - `S3_OUTPUT_BUCKET` (default: `oriane-crops`)
- Crop settings
  - `ORN_CROP_PROBES`, `ORN_CROP_CLIP_SECS`, `ORN_CROP_SAFE_MARGIN`
  - `ORN_CROP_DETECT_ARGS`, `ORN_CROP_ENCODER`, `ORN_CROP_PRESET`, `ORN_CROP_TUNE`, `ORN_CROP_CQ`
- RabbitMQ
  - `RABBITMQ_QUEUE` (default: `video-cropper`)
  - `RABBITMQ_NEXT_QUEUE` (default: `video-to-frames`)

## ETL 02 – Video to Frames (`etls/02_video-to-frames`)

- S3 buckets
  - `S3_INPUT_BUCKET` (default: `oriane-crops`)
  - `S3_OUTPUT_BUCKET` (default: `oriane-frames`)
- Frame extraction & filtering
  - `MIN_FRAMES`, `SCENE_THRESH`, `TOLERANCE`, `SOLID_MIN_DIM`, `SOLID_STD_THRESH`
  - `ENABLE_DEDUP` (boolean), `EXTRACT_ALL_FRAMES` (boolean), `FRAME_STRIDE`
- RabbitMQ
  - `RABBITMQ_QUEUE` (default: `video-to-frames`)
  - `RABBITMQ_NEXT_QUEUE` (default: `frames-to-embeddings`)

## ETL 03 – Frames to Embeddings (`etls/03_frames-to-embeddings`)

- S3 frames
  - `S3_FRAMES_BUCKET` (default: `oriane-frames`)
- Qdrant connection
  - Preferred single var: `QDRANT_URL`
  - Host/port/scheme aliases supported: `QDRANT_HOST`, `QDRANT_HTTP_PORT` (alias: `QDRANT_PORT`), `QDRANT_SCHEME`
  - `QDRANT_API_KEY`
  - `QDRANT_PREFER_GRPC` (boolean), `QDRANT_TIMEOUT_SECONDS`
  - Collections:
    - Frames: `QDRANT_FRAMES_COLLECTION` (alias: `QDRANT_COLLECTION`)
    - Videos: `QDRANT_VIDEO_COLLECTION`
- Embedding model
  - `MODEL_NAME` (default: `openai/clip-vit-base-patch32`)
  - `MODEL_DEVICE` (default: `cpu`)
  - `MODEL_BATCH_SIZE` (default: `32`)
  - `EMBEDDING_DIMENSION` (default: `512`)
- RabbitMQ
  - `RABBITMQ_QUEUE` (default: `frames-to-embeddings`)

## Message schema (minimal)

```json
{
  "platform": "<youtube|vimeo|...>",
  "code": "<content-code>",
  "job_id": "<optional>"
}
```

Notes

- Per‑ETL message enrichments may be added, but the minimal shape above is sufficient for the pipeline hand‑off.
- DLQ naming convention: `<queue>.dlq` and `<queue>.permanent-dlq` (if app‑level retries are enabled).
