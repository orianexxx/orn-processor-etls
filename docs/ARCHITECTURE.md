### Approach 4 – Asynchronous, queue‑centric processor

![architecture](./arch.png)

This repository implements the async pipeline shown above. Each ETL is an independent worker consuming from its RabbitMQ queue and emitting artifacts to S3 or Qdrant. Scaling is handled horizontally (optional: via KEDA). Health endpoints are exposed per service and can be scraped by monitoring.

#### Components

- **RabbitMQ**: broker with four queues
  - `video-cropper`: input for ETL 01 (cropper)
  - `video-to-frames`: input for ETL 02 (frames)
  - `frames-to-embeddings`: input for ETL 03 (embeddings)
  - `DLQ`: dead‑letter queue for poison/dead messages (per‑queue: `<queue>.dlq`, `<queue>.permanent-dlq`)
- **ETL 01 – video-cropper.py**
  - Input: `video-cropper`
  - Reads `.mp4` from `oriane-contents` (S3)
  - Writes cropped `.mp4` to `oriane-crops` (S3)
  - On success: emits a message for ETL 02 (see Queues & messages)
- **ETL 02 – video-to-frames.py**
  - Input: `video-to-frames`
  - Reads cropped `.mp4` from `oriane-crops` (S3)
  - Writes frames `.png[]` to `oriane-frames` (S3)
  - On success: emits a message for ETL 03
- **ETL 03 – frames-to-embeddings.py**
  - Input: `frames-to-embeddings`
  - Reads `.png[]` from `oriane-frames` (S3)
  - Computes embeddings and upserts vectors to Qdrant (collection configurable via `QDRANT_FRAMES_COLLECTION` or alias `QDRANT_COLLECTION`)
- **Qdrant**: vector database for embeddings
- **KEDA (optional)**: scales worker Deployments based on queue depth

#### Flow (happy path)

1. Produce message to `video-cropper` with the source video location
2. ETL 01 downloads from `oriane-contents`, crops, uploads to `oriane-crops`
3. ETL 01 emits message to `video-to-frames`
4. ETL 02 downloads cropped video, produces frames to `oriane-frames`
5. ETL 02 emits message to `frames-to-embeddings`
6. ETL 03 downloads frames, computes embeddings, upserts to Qdrant

Failures for any ETL are routed to the **DLQ** according to retry policy (app‑level retries default to disabled). See `docs/QUEUES.md` for message shapes and environment variables to align queue names between code and infrastructure.

#### Health and observability

- Each ETL exposes HTTP health endpoints (`/health`, `/ready`, optional `/metrics`)
- Services are exposed internally in‑cluster; use port‑forwards locally (see `docs/LOCAL.md`)
- Example ports with run‑local: 18080 (ETL 01), 18081 (ETL 02), 18082 (ETL 03)
