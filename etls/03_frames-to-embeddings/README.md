# Frames → Embeddings ETL Service

Consumes RabbitMQ messages, downloads frames from S3 (oriane-frames/<platform>/<code>/\*.png), computes CLIP embeddings on CPU, and upserts them into a Qdrant collection.

## Configuration

Use config/.env.sample as a template. Copy it to config/.env and adjust values.

Key variables:

- RABBITMQ_HOST, RABBITMQ_PORT, RABBITMQ_USERNAME, RABBITMQ_PASSWORD, RABBITMQ_QUEUE
- AWS_REGION, S3_FRAMES_BUCKET
- QDRANT_URL (or QDRANT_HOST/QDRANT_PORT/QDRANT_SCHEME), QDRANT_API_KEY, QDRANT_FRAMES_COLLECTION (alias: QDRANT_COLLECTION), EMBEDDING_DIMENSION
- MODEL_NAME, MODEL_DEVICE, MODEL_BATCH_SIZE

## Run

- Install with Poetry:
  poetry install --no-root
- Start service:
  poetry run python3 src/main.py

The service expects messages like:
{
"platform": "instagram",
"code": "C_2tlNVJHjo",
"job_id": "job-123"
}

## Notes

- Embeddings are computed on CPU by default (MODEL_DEVICE=cpu).
- The service creates the Qdrant collection if not present, using cosine distance and the configured embedding vector size.
