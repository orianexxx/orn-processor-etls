## Video Image ETLs

This package contains a three-stage ETL pipeline for processing video content into image embeddings:

- **01 Video Cropper**: crops borders and cleans frames for downstream processing.
- **02 Video to Frames**: extracts representative frames, performs deduplication and scene detection.
- **03 Frames to Embeddings**: computes vector embeddings for frames and writes them to Qdrant.

Each ETL is a self-contained service with its own Docker image, configuration, tests, and README.

### ETL modules

- 01 Cropper: see `video-etls/image/01_video-cropper/README.md`
- 02 Frames: see `video-etls/image/02_video-to-frames/README.md`
- 03 Embeddings: see `video-etls/image/03_frames-to-embeddings/README.md`

### Directory layout

```
video-etls/image/
  ├─ 01_video-cropper/
  ├─ 02_video-to-frames/
  ├─ 03_frames-to-embeddings/
  ├─ _test/
  └─ push_images.sh
```

## Prerequisites

- Docker 24+ and Docker Compose
- AWS CLI v2 configured with either a profile or environment credentials
- Access to AWS ECR and IAM permissions to create repos and push images
- Local ports for RabbitMQ and Qdrant available (used by the local test runner)

## Configuration

Each ETL reads configuration from its own `.env` file under the `config/` directory:

- `video-etls/image/01_video-cropper/config/.env`
- `video-etls/image/02_video-to-frames/config/.env`
- `video-etls/image/03_frames-to-embeddings/config/.env`

Populate these with your S3, RabbitMQ, and any service-specific settings (see each ETL’s README for details).

## Build and push images to ECR

You can push images individually or all at once.

### Push all ETLs

Run the orchestrator `video-etls/image/push_images.sh` to process every ETL directory that contains a `push_image.sh`:

```bash
cd video-etls/image
./push_images.sh -t dev -P my-aws-profile
```

Common flags:

- `-t, --tag <tag>`: tag to apply to all images (default: `latest`)
- `-P, --profile <name>`: AWS CLI profile to use
- `--prefer-env`: prefer environment AWS credentials over local profile
- `--skip-build`: skip building images and push existing local images
- `--only <pattern>`: only process ETLs matching a shell pattern (repeatable). Example: `--only 01_*` or `--only *frames*`
- `--continue-on-error`: continue with remaining ETLs if one fails

Any arguments after `--` are forwarded to each ETL’s `push_image.sh` (useful for build options):

```bash
./push_images.sh -t dev -P my-aws-profile -- --no-cache -p linux/amd64
```

### Push a single ETL

Each ETL exposes its own `push_image.sh`. Example for the cropper:

```bash
cd video-etls/image/01_video-cropper
./push_image.sh -t dev -P my-aws-profile
```

Notes:

- Repositories are created automatically in ECR if missing.
- The scripts log in to ECR and push both the requested tag and ensure `latest` exists when a non-`latest` tag is used.

## Local end‑to‑end test pipeline

The `_test` folder contains a self-contained e2e runner that exercises `01 -> 02 -> 03` locally with Docker containers and a local RabbitMQ.

Contents:

- `video-etls/image/_test/test.sh`: orchestrates Qdrant and RabbitMQ, builds images, runs the three ETLs, publishes messages, and tails logs.
- `video-etls/image/_test/test_messages.json`: sample messages used by the publisher.

Run the full local pipeline:

```bash
cd video-etls/image/_test
# Optionally limit messages processed to keep it fast
LIMIT=5 ./test.sh
```

Environment variables (optional overrides):

- `LIMIT`: number of messages from `test_messages.json` to process (default `3`).
- `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_VHOST`, `RABBITMQ_USERNAME`, `RABBITMQ_PASSWORD`: connection settings used by the ETLs and publisher.

Requirements for the local test:

- Docker must be installed and running.
- Compose files expected at `qdrant/docker-compose.yml` and `rabbit-mq/docker-compose.yml` in the repo root will be used to start services.
- Each ETL’s `config/.env` should be set appropriately before running.

## Troubleshooting

- ECR auth errors: verify `aws sts get-caller-identity` succeeds for the selected profile or environment credentials.
- Push timeouts: set `PUSH_TIMEOUT=3000` (seconds) in the environment for ETLs that support it (e.g., embeddings).
- RabbitMQ connection issues in local tests: ensure ports are free and containers are healthy; try `docker compose ps` in `rabbit-mq/`.
- Missing ECR repo: scripts auto-create repositories; ensure IAM permission `ecr:CreateRepository` is granted.

## FAQ

- Why are images tagged `latest`? The project standard uses `latest` as the default image tag for convenience; specify `-t` to use an explicit version when required.

## Contributors

- Alex Colls
