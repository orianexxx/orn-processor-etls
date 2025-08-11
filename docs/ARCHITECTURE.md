### Approach 4 – Asynchronous, queue‑centric processor

![architecture](./arch.png)

This repository implements the async pipeline shown above. Each ETL is an independent worker consuming from its RabbitMQ queue and emitting artifacts to S3 or Qdrant. Scaling is handled horizontally (optional: via KEDA).

#### Components

- **RabbitMQ**: broker with four queues
  - `video-cropper-queue`: input for ETL 01 (cropper)
  - `video-to-frames-queue`: input for ETL 02 (frames)
  - `frames-to-embeddings-queue`: input for ETL 03 (embeddings)
  - `DLQ`: dead‑letter queue for poison/dead messages
- **ETL 01 – video-cropper.py**
  - Input: `video-cropper-queue`
  - Reads `.mp4` from `oriane-contents` (S3)
  - Writes cropped `.mp4` to `oriane-crops` (S3)
  - On success: emits a message for ETL 02 (see Queues & messages)
- **ETL 02 – video-to-frames.py**
  - Input: `video-to-frames-queue`
  - Reads cropped `.mp4` from `oriane-crops` (S3)
  - Writes frames `.png[]` to `oriane-frames` (S3)
  - On success: emits a message for ETL 03
- **ETL 03 – frames-to-embeddings.py**
  - Input: `frames-to-embeddings-queue`
  - Reads `.png[]` from `oriane-frames` (S3)
  - Computes embeddings and upserts vectors to `qdrant`
- **Qdrant**: vector database for embeddings
- **KEDA (optional)**: scales worker Deployments based on queue depth

#### Flow (happy path)

1. Produce message to `video-cropper-queue` with the source video location
2. ETL 01 downloads from `oriane-contents`, crops, uploads to `oriane-crops`
3. ETL 01 emits message to `video-to-frames-queue`
4. ETL 02 downloads cropped video, produces frames to `oriane-frames`
5. ETL 02 emits message to `frames-to-embeddings-queue`
6. ETL 03 downloads frames, computes embeddings, upserts to Qdrant

Failures for any ETL are routed to the **DLQ** according to retry policy. See `docs/QUEUES.md` for message shapes and environment variables to align queue names between code and infrastructure.

#### Health and observability

- Each ETL exposes HTTP health endpoints (`/health`, `/ready`, optional `/metrics`)
- Services are exposed internally in‑cluster; use port‑forwards locally (see `docs/LOCAL.md`)
