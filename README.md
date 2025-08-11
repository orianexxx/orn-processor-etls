### ORN Processor ETLs

Queue‑centric video processing pipeline with three ETLs and shared infra (RabbitMQ, Qdrant). CPU images only by default.

#### Quick start

```bash
bash run-local.sh
```

This will build images, create a Kind cluster, deploy `k8s/local/`, start port‑forwards, and print endpoints.

#### Default endpoints

- **RabbitMQ AMQP**: `amqp://localhost:5672`
- **RabbitMQ UI**: `http://localhost:15672`
- **Qdrant HTTP**: `http://localhost:6333`
- **ETL 01 (video-cropper)**: `http://localhost:18080/health` | `/ready` | `/metrics`
- **ETL 02 (video-to-frames)**: `http://localhost:18081/health` | `/ready`
- **ETL 03 (frames-to-embeddings)**: `http://localhost:18082/health` | `/ready`

#### Documentation

- Architecture: see `docs/ARCHITECTURE.md` (diagram `docs/arch.png`)
- Local development: `docs/LOCAL.md`
- Queues and message contracts: `docs/QUEUES.md`

#### Kubernetes manifests

- Local manifests live in `k8s/local/` and are applied by `run-local.sh` via kustomize
- Images can be overridden in `k8s/local/kustomization.yaml`

#### Project structure

- `video-etls/image/01_video-cropper` – crop `.mp4` → `.mp4` (S3: contents → crops)
- `video-etls/image/02_video-to-frames` – `.mp4` → `.png[]` (S3: crops → frames)
- `video-etls/image/03_frames-to-embeddings` – `.png[]` → vectors (Qdrant)
