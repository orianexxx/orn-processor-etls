## Oriane ORN Processor ETLs

Message-driven ETL pipeline to process videos into image embeddings, backed by RabbitMQ and Qdrant. This repo contains three ETL services, shared utilities, and Kubernetes manifests.

- Full architecture: `docs/ARCHITECTURE.md`
- Local guide: `docs/LOCAL.md`
- Queues & message contracts: `docs/QUEUES.md`
- Configuration reference: `docs/CONFIG.md`

### High-level flow

- 01 Video Cropper → 02 Video to Frames → 03 Frames to Embeddings → Qdrant

### Services overview

- **RabbitMQ**: Shared queueing for all ETLs. One-command setup for Docker or Kubernetes; management UI at `http://localhost:15672`.
  - Docs: `rabbitmq/README.md`
- **Qdrant**: Vector database for embeddings. Local dev via Docker Compose; HTTP API at `http://localhost:6333`.
  - Docs: `qdrant/README.md`
- **ETLs**: Each is a self-contained Python service with its own config, Dockerfile, and tests.
  - Top-level ETLs guide: `etls/README.md`

### ETL services

- **01 – Video Cropper** (`etls/01_video-cropper/`)

  - Crops black borders and cleans frames using FFmpeg. Consumes messages from RabbitMQ, reads from S3, writes cropped video to S3.
  - Key files: `main.py`, `src/border_crop.py`, `config/config.py`
  - Docs: `etls/01_video-cropper/README.md`
  - Queue: `video-cropper.q`
  - S3: input `oriane-contents/<platform>/<code>/video.mp4`, output `oriane-crops/<platform>/<code>/video.mp4`

- **02 – Video to Frames** (`etls/02_video-to-frames/`)

  - Extracts representative frames from cropped videos (scene detection + heuristics), optional deduplication. S3 in/out, RabbitMQ-driven.
  - Key files: `main.py`, `src/scene_frame.py`, `src/deduplication.py`, `config/config.py`
  - Docs: `etls/02_video-to-frames/README.md`
  - Queue: `video-to-frames.q`
  - S3: input `oriane-crops/<platform>/<code>/video.mp4`, output `oriane-frames/<platform>/<code>/<seq>_<second.float2>.png`

- **03 – Frames to Embeddings** (`etls/03_frames-to-embeddings/`)
  - Computes CLIP embeddings for frames on CPU and upserts into Qdrant. Creates collection if missing.
  - Key files: `src/embedding_processor.py`, `src/embedding_job.py`, `config/config.py`
  - Docs: `etls/03_frames-to-embeddings/README.md`
  - Queue: `frames-to-embeddings.q`
  - S3: input `oriane-frames/<platform>/<code>/*.png`
  - Qdrant: upserts into collection defined by `QDRANT_COLLECTION`

### Kubernetes manifests

- Manifests for deploying services, jobs, autoscaling, and networking policies live in `k8s/`.
  - Docs: `k8s/README.md`

### Shared utilities

- Reusable clients, handlers, and service scaffolding under `etls/utils/`.
  - Docs: `etls/utils/README.md` (if present)

### Documentation

- Architecture: `docs/ARCHITECTURE.md` — pipeline components, data flow, health/observability
- Queues & Messages: `docs/QUEUES.md` — queue names, message shapes, DLQ/retry configuration, per‑ETL envs
- Local Guide: `docs/LOCAL.md` — `run-local.sh`, prerequisites, endpoints, port‑forwards
- Configuration Reference: `docs/CONFIG.md` — consolidated env vars (common + per ETL), Qdrant URL/collection aliases

### Directory layout

```
orn-processor-etls/
  ├─ etls/
  │  ├─ 01_video-cropper/
  │  ├─ 02_video-to-frames/
  │  ├─ 03_frames-to-embeddings/
  │  └─ utils/
  ├─ qdrant/
  ├─ rabbitmq/
  ├─ k8s/
  └─ docs/
```

### Prerequisites

- Docker 24+ and Docker Compose
- AWS CLI v2 configured (profile or environment credentials)
- Local ports available: RabbitMQ 5672/15672, Qdrant 6333/6334

### Quick start (local)

1. Start infra locally

```bash
cd rabbitmq && ./start.sh          # Start RabbitMQ (Docker mode)
cd ../qdrant && docker compose up -d
```

Alternative: Start with Kubernetes

```bash
cd rabbitmq && ./start.sh k8s      # Start RabbitMQ (Kubernetes mode)
```

2. Run an ETL locally (example: cropper E2E test)

```bash
cd etls/01_video-cropper
bash test/test.sh
```

Fill `config/.env` for each ETL as needed (RabbitMQ, S3, and service-specific settings). See each ETL’s README for variables.

Alternative: one-shot local cluster with Kind

```bash
bash run-local.sh
# Creates a Kind cluster, loads ETL images, applies k8s/local overlays,
# and starts port-forwards. See endpoints in `docs/LOCAL.md`.
```

### Configuration

- RabbitMQ (all ETLs): `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_VHOST`, `RABBITMQ_USERNAME`, `RABBITMQ_PASSWORD`, `RABBITMQ_QUEUE_NAME`
- S3/AWS (as used by each ETL): `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_INPUT_BUCKET`, `S3_OUTPUT_BUCKET`, or per-service variables
- Qdrant (embeddings): prefer `QDRANT_URL`; or derive from `QDRANT_HOST` + `QDRANT_HTTP_PORT` (alias: `QDRANT_PORT`) + `QDRANT_SCHEME`. Collections: `QDRANT_FRAMES_COLLECTION` (alias: `QDRANT_COLLECTION`), `QDRANT_VIDEO_COLLECTION`. API key via `QDRANT_API_KEY`. Embedding size via `EMBEDDING_DIMENSION`.
- Service runtime: `LOG_LEVEL`, `HEALTH_CHECK_PORT`, optional `MESSAGE_LIMIT`

Per-service `.env` lives under: `etls/<service>/config/.env`. See `docs/QUEUES.md` for message shapes and queue names.

### Build and push images

- Push all ETLs: `etls/push_images.sh` (builds and pushes every ETL that has `push_image.sh`)

```bash
cd etls
./push_images.sh -t dev -P my-aws-profile
```

- Push single ETL example (cropper):

```bash
cd etls/01_video-cropper
./push_image.sh -t dev -P my-aws-profile
```

Repositories are auto-created in ECR if missing. When using non-`latest` tags, scripts also ensure `latest` exists for convenience.

### Conventions

- **Docker image tags**: default to `latest` unless specified otherwise.

### Operations and health

- Health endpoints: `/health` and `/ready` on each service; embeddings may expose `/metrics`
- Common issues and tips:
  - ECR auth: verify `aws sts get-caller-identity` for the selected profile
  - RabbitMQ connectivity: ensure ports free; check `docker compose ps` in `rabbitmq/`
  - Local Qdrant: `docker compose ps` in `qdrant/`, health at `http://localhost:6333/healthz`
  - Increase push timeout for slow networks, e.g. `PUSH_TIMEOUT=3000`

### Queues and messages

- Queues:

  - `video-cropper.q` → ETL 01
  - `video-to-frames.q` → ETL 02
  - `frames-to-embeddings.q` → ETL 03
  - `*.dlq` for dead-letter routing (auto-configured)

- Message shape (minimal):

```json
{
  "platform": "<youtube|vimeo|...>",
  "code": "<content-code>",
  "job_id": "<optional>"
}
```

See `docs/QUEUES.md` for details and per-ETL contracts.

### Deployment (Kubernetes)

- Manifests under `k8s/` support Jobs/Deployments, ConfigMaps/Secrets, HPA, PDB, Services, and NetworkPolicies
- Apply with kubectl or Kustomize overlays; see examples in `k8s/README.md`
- Ensure secrets and config maps provide RabbitMQ, S3, and Qdrant settings

### Repository READMEs

- Root: this file
- ETLs overview: `etls/README.md`
- 01 Video Cropper: `etls/01_video-cropper/README.md`
- 02 Video to Frames: `etls/02_video-to-frames/README.md`
- 03 Frames to Embeddings: `etls/03_frames-to-embeddings/README.md`
- RabbitMQ: `rabbitmq/README.md`
- Qdrant: `qdrant/README.md`
- Kubernetes: `k8s/README.md`

### Testing

- Each ETL ships an end-to-end test runner under its `test/` directory
- Example (cropper): `etls/01_video-cropper/test/test.sh`

### Changelog

- See `CHANGELOG.md`

### Contributors

- Alex Colls — alex@oriane.xyz
