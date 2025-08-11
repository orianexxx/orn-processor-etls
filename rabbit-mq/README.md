# Shared RabbitMQ for all ETLs

Usage

1. Start locally

```bash
cd rabbit-mq
docker compose up -d
```

Management UI: http://localhost:15672 (guest/guest by default)

2. Environment variables for ETLs

- RABBITMQ_HOST=localhost
- RABBITMQ_PORT=5672
- RABBITMQ_USERNAME=guest
- RABBITMQ_PASSWORD=guest
- RABBITMQ_QUEUE=<etl-specific-queue>

3. Per-ETL queues

Set `RABBITMQ_QUEUE` differently per ETL, e.g.:

- video-cropper: `video-cropper`
- video-to-frames: `video-to-frames`
- frames-to-embeddings: `frames-to-embeddings`

4. Production

Point the same env vars to your production RabbitMQ endpoint. Each ETL must keep a distinct `RABBITMQ_QUEUE`. If you manage infra with Kubernetes, ensure Secrets/ConfigMaps set the same variables appropriately.
