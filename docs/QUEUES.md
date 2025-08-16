### Queues and message contracts

- **video-cropper.q** (input → ETL 01)
  - Message:
    ```json
    {
      "platform": "youtube|vimeo|...",
      "code": "<content-code>",
      "job_id": "<optional>"
    }
    ```
- **video-to-frames.q** (input → ETL 02)
  - Message (emitted by ETL 01 on success):
    ```json
    { "platform": "<platform>", "code": "<code>", "job_id": "<optional>" }
    ```
- **frames-to-embeddings.q** (input → ETL 03)
  - Message (emitted by ETL 02 on success):
    ```json
    {
      "platform": "<platform>",
      "code": "<code>",
      "job_id": "<optional>"
    }
    ```
- **DLQ**
  - Any ETL may route permanent failures to DLQ after retries.

### Queue names (env)

- ETL 01: `RABBITMQ_QUEUE_NAME=video-cropper.q`
- ETL 02: `RABBITMQ_QUEUE_NAME=video-to-frames.q`
- ETL 03: `RABBITMQ_QUEUE_NAME=frames-to-embeddings.q`
- DLQ names follow `<queue>.dlq` pattern (automatically configured with dead letter exchanges)
- Next queue exchanges: `video-to-frames.qx`, `frames-to-embeddings.qx`

### Retry & DLQ

- App-level retries are disabled by default (`MAX_RETRIES=0`). If you enable retries, use a dedicated DLX with TTL to avoid hot-loop. Recommended envs:
  - `DLQ_ENABLED=true`
  - `DLQ_QUEUE_NAME=<queue>.dlq`
  - `DLQ_EXCHANGE=<queue>.dlx` (avoid using a shared `dlx` name)
  - `RETRY_BACKOFF_BASE=60000` (ms), `RETRY_BACKOFF_MULTIPLIER=2.0`, `RETRY_BACKOFF_MAX=300000`

### Environment variables (by ETL)

- ETL 01 (cropper):

  - `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USERNAME=etl_e2e_user`, `RABBITMQ_PASSWORD=etl_e2e_pass_123`, `RABBITMQ_VHOST`, `RABBITMQ_QUEUE_NAME`, `RABBITMQ_DLQ_EXCHANGE_NAME`, `RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME`
  - `S3_INPUT_BUCKET=oriane-contents`, `S3_OUTPUT_BUCKET=oriane-crops`
  - Crop params: `ORN_CROP_PROBES`, `ORN_CROP_CLIP_SECS`, `ORN_CROP_SAFE_MARGIN`, `ORN_CROP_DETECT_ARGS`, `ORN_CROP_ENCODER`, `ORN_CROP_PRESET`, `ORN_CROP_TUNE`, `ORN_CROP_CQ`

- ETL 02 (video-to-frames):

  - `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USERNAME=etl_e2e_user`, `RABBITMQ_PASSWORD=etl_e2e_pass_123`, `RABBITMQ_VHOST`, `RABBITMQ_QUEUE_NAME`, `RABBITMQ_DLQ_EXCHANGE_NAME`, `RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME`
  - `S3_INPUT_BUCKET=oriane-crops`, `S3_OUTPUT_BUCKET=oriane-frames`
  - Processing: `MIN_FRAMES`, `SCENE_THRESH`, `TOLERANCE`, `SOLID_MIN_DIM`, `SOLID_STD_THRESH`, `ENABLE_DEDUP`

- ETL 03 (frames-to-embeddings):
  - `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USERNAME=etl_e2e_user`, `RABBITMQ_PASSWORD=etl_e2e_pass_123`, `RABBITMQ_VHOST`, `RABBITMQ_QUEUE_NAME`, `RABBITMQ_DLQ_EXCHANGE_NAME`
  - Qdrant URL resolution accepts either `QDRANT_URL` or host/port/scheme variables: `QDRANT_HOST`, `QDRANT_HTTP_PORT` (alias: `QDRANT_PORT`), `QDRANT_SCHEME`
  - Qdrant collections: prefer `QDRANT_FRAMES_COLLECTION`; legacy alias `QDRANT_COLLECTION` is supported. Videos collection via `QDRANT_VIDEO_COLLECTION`.
  - S3 frames: `S3_FRAMES_BUCKET` (defaults to `oriane-frames`)
  - Model: `MODEL_NAME`, `MODEL_DEVICE`, `MODEL_BATCH_SIZE`, `EMBEDDING_DIMENSION`

See per‑service `config/.env.sample` for a full list and defaults.
