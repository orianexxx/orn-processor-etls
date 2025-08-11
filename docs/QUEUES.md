### Queues and message contracts

- **video-cropper-queue** (input → ETL 01)
  - Message:
    ```json
    {
      "platform": "youtube|vimeo|...",
      "code": "<content-code>",
      "job_id": "<optional>",
      "input_s3_key": "oriane-contents/<platform>/<code>/video.mp4"
    }
    ```
- **video-to-frames-queue** (input → ETL 02)
  - Message (emitted by ETL 01 on success):
    ```json
    { "platform": "<platform>", "code": "<code>", "job_id": "<optional>" }
    ```
- **frames-to-embeddings-queue** (input → ETL 03)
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

- ETL 01: `RABBITMQ_QUEUE=video-cropper-queue`
- ETL 02: `RABBITMQ_QUEUE=video-to-frames-queue`
- ETL 03: `RABBITMQ_QUEUE=frames-to-embeddings-queue`
- DLQ names follow `<queue>.dlq` and `<queue>.failed` where applicable.

### Retry & DLQ

- Each ETL config supports max retries and exponential backoff. See service `config.py` files per ETL for env vars (`MAX_RETRIES`, `RETRY_BACKOFF_*`).
