# Shared Qdrant for all ETLs

Usage

1. Start locally

```bash
cd qdrant
docker compose up -d
```

HTTP API: http://localhost:6333  
Health endpoint: http://localhost:6333/healthz  
(gRPC is exposed on port 6334)

2. Environment variables for ETLs

- QDRANT_HOST=localhost
- QDRANT_HTTP_PORT=6333
- QDRANT_GRPC_PORT=6334
- QDRANT_COLLECTION=<etl-specific-collection>

3. Per-ETL collections

Set `QDRANT_COLLECTION` differently per ETL, e.g.:

- video-cropper: `video-cropper`
- video-to-frames: `video-to-frames`
- frames-to-embeddings: `frames-to-embeddings`

4. Production

Point the same env vars to your production Qdrant endpoint. If you manage infra with Kubernetes, ensure Secrets/ConfigMaps set the same variables appropriately. Keep per-ETL collections distinct.
