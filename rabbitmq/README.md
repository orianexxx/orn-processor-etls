# Shared RabbitMQ for all ETLs

🐰 **One-command setup for developers** - Get RabbitMQ running instantly for ETL testing!

## 🚀 Quick Start (Recommended)

```bash
cd rabbitmq
./start.sh          # Start with Docker (fastest)
# OR
./start.sh k8s      # Start with Kubernetes (with helm, production-like)
```

**That's it!** RabbitMQ will be running with all ETL queues, exchanges, and bindings pre-configured:

- `video-cropper.q` (for ETL 01) + dead letter queue
- `video-to-frames.q` (for ETL 02) + dead letter queue
- `frames-to-embeddings.q` (for ETL 03) + dead letter queue
- `video-to-frames.qx`, `frames-to-embeddings.qx` (next queue exchanges)
- All dead letter exchanges and routing configured

## 🛑 Stop RabbitMQ

```bash
./stop.sh           # Stop Docker version
# OR
./stop.sh k8s       # Stop Kubernetes version
```

## 📋 Connection Details

### Docker Mode (Default)

- **AMQP**: `localhost:5672`
- **Management UI**: http://localhost:15672
- **Username/Password**: `etl_e2e_user`/`etl_e2e_pass_123`

### Kubernetes Mode

- **AMQP**: `orn-rabbitmq.processor.svc.cluster.local:5672`
- **Username/Password**: `etl_e2e_user`/`etl_e2e_pass_123`
- **Local Access**: Use `kubectl port-forward` (script shows commands)

## 🔧 Manual Deployment Options

### 1. Docker Compose (Manual)

```bash
docker compose up -d
```

### 2. Kubernetes/Helm (Manual)

#### Prerequisites

- Helm 3.x installed
- kubectl configured for your cluster
- Access to install charts in your namespace

#### Quick Deploy

```bash
cd rabbitmq
./start.sh k8s
```

#### Manual Deploy

```bash
# Add Bitnami repository
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo update

# Deploy RabbitMQ
helm upgrade --install orn-rabbitmq bitnami/rabbitmq \
    --namespace your-namespace \
    --values values.yaml \
    --wait
```

#### Access RabbitMQ

```bash
# Port forward for local access
kubectl port-forward svc/rabbitmq 15672:15672  # Management UI
kubectl port-forward svc/rabbitmq 5672:5672    # AMQP

# Management UI: http://localhost:15672
# Username: oriane
# Password: oriane
```

#### Undeploy

```bash
./stop.sh k8s
```

## Configuration

The Helm deployment uses the configuration in `values.yaml` which includes:

- **Authentication**: Username `oriane`, Password `oriane`
- **Resources**: 200m CPU / 256Mi RAM (requests), 500m CPU / 512Mi RAM (limits)
- **Persistence**: 1Gi storage with GP2 storage class
- **High Availability**: Pod disruption budget, health checks
- **Monitoring**: Prometheus metrics enabled
- **Plugins**: Management UI and Kubernetes peer discovery

## 🔌 Environment Variables for ETLs

The startup script will show you the exact environment variables to use. Here's what each ETL needs:

### For Docker Mode

```bash
export RABBITMQ_HOST=localhost
export RABBITMQ_PORT=5672
export RABBITMQ_USERNAME=etl_e2e_user
export RABBITMQ_PASSWORD=etl_e2e_pass_123

# Per-ETL queue names (use the .q suffix):
export RABBITMQ_QUEUE_NAME=video-cropper.q        # For ETL 01
export RABBITMQ_QUEUE_NAME=video-to-frames.q      # For ETL 02
export RABBITMQ_QUEUE_NAME=frames-to-embeddings.q # For ETL 03

# Additional ETL-specific variables:
export RABBITMQ_VHOST=/
export RABBITMQ_PROTOCOL=amqp
export RABBITMQ_DLQ_EXCHANGE_NAME=video-cropper.dlx           # Dead letter exchange
export RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME=video-to-frames.qx   # Next queue exchange
```

### For Kubernetes Mode

```bash
export RABBITMQ_HOST=orn-rabbitmq.processor.svc.cluster.local
export RABBITMQ_PORT=5672
export RABBITMQ_USERNAME=etl_e2e_user
export RABBITMQ_PASSWORD=etl_e2e_pass_123

# Same queue names as Docker mode:
export RABBITMQ_QUEUE_NAME=video-cropper.q        # For ETL 01
export RABBITMQ_QUEUE_NAME=video-to-frames.q      # For ETL 02
export RABBITMQ_QUEUE_NAME=frames-to-embeddings.q # For ETL 03

# Additional ETL-specific variables:
export RABBITMQ_VHOST=/
export RABBITMQ_PROTOCOL=amqp
```

## 🔄 Queue Architecture

The setup creates a complete ETL pipeline with proper error handling:

### Main Queues

- `video-cropper.q` → ETL 01 processes videos
- `video-to-frames.q` → ETL 02 processes frames
- `frames-to-embeddings.q` → ETL 03 processes embeddings

### Exchanges & Routing

- `video-to-frames.qx` → Routes messages from ETL 01 to ETL 02
- `frames-to-embeddings.qx` → Routes messages from ETL 02 to ETL 03
- `*.dlx` → Dead letter exchanges for failed messages

### Dead Letter Queues

- `video-cropper.dlq` → Failed messages from ETL 01
- `video-to-frames.dlq` → Failed messages from ETL 02
- `frames-to-embeddings.dlq` → Failed messages from ETL 03

## Files

- `Chart.yaml`: Helm chart metadata and dependencies
- `values.yaml`: Helm chart configuration values
- `docker-compose.yml`: Local Docker Compose setup
- `start.sh`: Automated startup script (Docker or Kubernetes)
- `stop.sh`: Automated stop script (Docker or Kubernetes)
- `config.json`: Complete queue, exchange, and binding definitions
- `manage-queues.sh`: Queue management utility (setup, purge, cleanup)
