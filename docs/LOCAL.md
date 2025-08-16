### Local developer guide

Run the full local stack with Kind and kustomize:

```bash
bash run-local.sh
```

Prerequisites:

- Docker
- kind
- kubectl

What the script does:

- Create or reuse Kind cluster `orn-local`
- Build and load CPU images for ETL 01/02/03
- Apply manifests from `k8s/local/` (RabbitMQ, Qdrant, ETLs)
- Start port‑forwards and print endpoints

Endpoints (defaults):

- RabbitMQ AMQP: `amqp://etl_e2e_user:etl_e2e_pass_123@localhost:5672`
- RabbitMQ UI: `http://localhost:15672` (etl_e2e_user/etl_e2e_pass_123)
- Qdrant HTTP: `http://localhost:6333`
- Qdrant gRPC: `localhost:6334`
- ETL 01: `http://localhost:18080/health` | `/ready` | `/metrics`
- ETL 02: `http://localhost:18081/health` | `/ready`
- ETL 03: `http://localhost:18082/health` | `/ready`

Notes:

- The script waits for Deployments to become Available before starting forwards.
- Port‑forwards remain active until you stop the script (Ctrl+C). The cluster is preserved.
- Per‑ETL environment variables should be configured via ConfigMaps/Secrets in `k8s/local/` if you need overrides.

Cleanup:

```bash
kind delete cluster --name orn-local
```
