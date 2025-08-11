### Local developer guide

Run the full local stack with Kind and kustomize:

```bash
bash run-local.sh
```

This will:

- Create Kind cluster `orn-local`
- Build and load CPU images for ETL 01/02/03
- Apply manifests `k8s/local/` (RabbitMQ, Qdrant, ETLs)
- Start port‑forwards and print endpoints

Endpoints (defaults):

- RabbitMQ AMQP: `amqp://localhost:5672`
- RabbitMQ UI: `http://localhost:15672`
- Qdrant HTTP: `http://localhost:6333`
- ETL 01: `http://localhost:18080/health` | `/ready` | `/metrics`
- ETL 02: `http://localhost:18081/health` | `/ready`
- ETL 03: `http://localhost:18082/health` | `/ready`

Stop forwards by terminating the script. Delete cluster:

```bash
kind delete cluster --name orn-local
```
