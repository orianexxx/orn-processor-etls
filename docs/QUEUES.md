### Queues and message contracts

- **video-cropper** (input → ETL 01)
  - Message:
    ```json
    {
      "platform": "youtube|vimeo|...",
      "code": "<content-code>",
      "job_id": "<optional>",
      "input_s3_key": "oriane-contents/<platform>/<code>/video.mp4"
    }
    ```
- **video-to-frames** (input → ETL 02)
  - Message (emitted by ETL 01 on success):
    ```json
    { "platform": "<platform>", "code": "<code>", "job_id": "<optional>" }
    ```
- **frames-to-embeddings** (input → ETL 03)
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

- ETL 01: `RABBITMQ_QUEUE=video-cropper`
- ETL 02: `RABBITMQ_QUEUE=video-to-frames`
- ETL 03: `RABBITMQ_QUEUE=frames-to-embeddings`
- DLQ names follow `<queue>.dlq` (and `<queue>.permanent-dlq` only if retries are enabled).

### Retry & DLQ

- App-level retries are disabled by default (`MAX_RETRIES=0`). If you enable retries, use the `<queue>.retry` queue with TTL to avoid hot-loop.
