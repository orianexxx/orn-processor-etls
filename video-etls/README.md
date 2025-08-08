Shared RabbitMQ usage across ETLs

For local development and CI:

1. Start the shared broker once at repo root

```bash
cd rabbit-mq
docker compose up -d
```

2. Configure each ETL to use its own queue name while pointing to the same host

- RABBITMQ_HOST=localhost
- RABBITMQ_PORT=5672
- RABBITMQ_USERNAME=guest
- RABBITMQ_PASSWORD=guest
- RABBITMQ_QUEUE=<etl-specific-queue>

Recommended queue names:

- video-cropper: `video-cropper`
- video-to-frames: `video-to-frames`
- frames-to-embeddings: `frames-to-embeddings`

In production, point the same variables to your production RabbitMQ endpoint; keep distinct queues per ETL.
