## Video Cropper ETL

Message-driven service that downloads videos from S3, detects black borders with FFmpeg, crops them, and uploads results back to S3. It consumes messages from RabbitMQ. The container image bundles FFmpeg and runs `python3 src/main.py`.

### What’s currently used

- Entry point: `src/main.py`
- Core processing: `src/core/border_crop.py`
- Configuration loader: `config/config.py` (`ServiceConfig.from_env`)
- Queue/S3 clients: `utils/py/clients/rabbitmq_client.py`, `utils/py/clients/s3_client.py`
- Container: `Dockerfile` (Poetry is used to install deps)

Other modules and large helper folders exist but are not required for running the service locally with Docker.

### Requirements

- Python 3.11+ (only if running without Docker; use Poetry)
- FFmpeg (the Docker image installs it)

### Minimal configuration (.env)

Use `config/.env` for all configuration (copy from `config/.env.sample`):

```
# --- AWS Region ---
AWS_REGION=us-east-1

# --- AWS Credentials (preferred by default) ---
# Set static credentials to be used by the service. If set, AWS_PROFILE is ignored.
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=

# --- Optional AWS Profile (ignored when keys above are set) ---
# AWS_PROFILE=default

# --- S3 Buckets ---
S3_INPUT_BUCKET=oriane-contents
S3_OUTPUT_BUCKET=oriane-crops

# --- S3 Endpoint ---
# Leave unset for AWS. Only set for custom S3-compatible endpoints (e.g., MinIO)
# S3_ENDPOINT_URL=http://localhost:9000

# --- RabbitMQ ---
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_USERNAME=guest
RABBITMQ_PASSWORD=guest
RABBITMQ_QUEUE=video-cropper

# --- Logging ---
LOG_LEVEL=INFO
```

### Quickstart (Docker)

1. Build the image

```
docker build -t video-cropper-etl:local .
```

2. Smoke test

```
docker run --rm video-cropper-etl:local --version
```

3. Run (requires RabbitMQ and S3/MinIO reachable via the env above)

```
docker run --rm --env-file config/.env video-cropper-etl:local
```

Notes:

- This service expects messages on RabbitMQ and access to S3/MinIO buckets.
- If you need a minimal local stack (RabbitMQ + MinIO), ask and we’ll provide a tiny compose file; the existing `docker/docker-compose.yml` is not used by this service.

### S3 path rules (enforced)

- Input key format examples: `youtube/dQw4w9WgXcQ/video.mp4`, `instagram/reel_123/video.mp4`
- Allowed platforms: `youtube`, `vimeo`, `instagram`, `tiktok`, `facebook`, `twitter`, `custom`
- Codes must match `[a-zA-Z0-9_-]+` and be ≤ 100 chars
- Output key format: `<platform>/<code>/video.mp4`

### Quick validation

Run the standalone validation to see examples of accepted/rejected paths:

```
poetry run python3 tests/test_s3_validation.py
```

### Project layout (essentials)

```
├── Dockerfile
├── pyproject.toml
├── config/
│   └── config.py
├── src/
│   ├── main.py
│   └── core/
│       └── border_crop.py
└── utils/
    └── py/
        └── clients/
            ├── rabbitmq_client.py
            └── s3_client.py
```

### FAQ

- Do I need the extra Dockerfiles and the large compose under `docker/`? No, not for this service.
- Do I need to install dependencies locally? No, use the Docker image. If you want local runs, use Poetry from `pyproject.toml`.

### License

MIT
