#!/usr/bin/env bash
set -euo pipefail

# Local K8s setup + deploy RabbitMQ, Qdrant, and ETL CPU images (01/02/03)
# Exposes local endpoints via port-forward and prints them.

CLUSTER_NAME="orn-local"
NAMESPACE="orn-local"

# Local forward ports
PF_RMQ_AMQP=5672
PF_RMQ_MGMT=15672
PF_QDRANT_HTTP=6333
PF_QDRANT_GRPC=6334
PF_ETL01=18080
PF_ETL02=18081
PF_ETL03=18082

# Image tags
IMG_ETL01="orn/video-cropper:local"
IMG_ETL02="orn/video-to-frames:local"
IMG_ETL03="orn/frames-to-embeddings:local"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"

require() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Error: '$1' not found in PATH. Please install it first." >&2
    exit 1
  fi
}

cleanup_port_forwards() {
  # Kill any background kubectl port-forward processes we started
  if [[ -n "${PF_PIDS:-}" ]]; then
    for pid in ${PF_PIDS}; do
      if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" || true
      fi
    done
  fi
}

trap cleanup_port_forwards EXIT INT TERM

main() {
  echo "[1/7] Checking prerequisites..."
  require docker
  require kind
  require kubectl

  echo "[2/7] Creating or reusing kind cluster '$CLUSTER_NAME'..."
  if ! kind get clusters | grep -qx "$CLUSTER_NAME"; then
    # Minimal kind config with extra port mappings is not necessary since we port-forward
    kind create cluster --name "$CLUSTER_NAME"
  else
    echo "Cluster '$CLUSTER_NAME' already exists; reusing."
  fi

  # Ensure kubectl uses this cluster
  kubectl cluster-info --context "kind-$CLUSTER_NAME" >/dev/null 2>&1 || true

  echo "[3/7] Building CPU images... (this can take several minutes)"
  # 01: video-cropper (build context: service folder)
  docker build -t "$IMG_ETL01" -f "$REPO_ROOT/video-etls/image/01_video-cropper/docker/Dockerfile.cpu" "$REPO_ROOT/video-etls/image/01_video-cropper"

  # 02: video-to-frames (build context: video-etls/ to include shared utils)
  docker build -t "$IMG_ETL02" -f "$REPO_ROOT/video-etls/image/02_video-to-frames/docker/Dockerfile" "$REPO_ROOT/video-etls"

  # 03: frames-to-embeddings (build context: service folder)
  docker build -t "$IMG_ETL03" -f "$REPO_ROOT/video-etls/image/03_frames-to-embeddings/docker/Dockerfile" "$REPO_ROOT/video-etls/image/03_frames-to-embeddings"

  echo "[4/7] Loading images into kind..."
  kind load docker-image "$IMG_ETL01" --name "$CLUSTER_NAME"
  kind load docker-image "$IMG_ETL02" --name "$CLUSTER_NAME"
  kind load docker-image "$IMG_ETL03" --name "$CLUSTER_NAME"

  echo "[5/7] Applying k8s manifests via kustomize (k8s/local)..."
  kubectl apply -k "$REPO_ROOT/k8s/local"

  echo "Waiting for RabbitMQ and Qdrant to be ready..."
  kubectl wait --for=condition=available --timeout=180s deployment/rabbitmq -n "$NAMESPACE"
  kubectl wait --for=condition=available --timeout=180s deployment/qdrant -n "$NAMESPACE"

  echo "[6/7] Waiting for ETL deployments to be ready..."
  kubectl wait --for=condition=available --timeout=180s deployment/etl-01-video-cropper -n "$NAMESPACE"
  kubectl wait --for=condition=available --timeout=180s deployment/etl-02-video-to-frames -n "$NAMESPACE"
  kubectl wait --for=condition=available --timeout=180s deployment/etl-03-frames-to-embeddings -n "$NAMESPACE"

  echo "[7/7] Starting local port-forwards..."
  PF_PIDS=""
  kubectl -n "$NAMESPACE" port-forward svc/rabbitmq ${PF_RMQ_AMQP}:5672 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/rabbitmq ${PF_RMQ_MGMT}:15672 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/qdrant ${PF_QDRANT_HTTP}:6333 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/qdrant ${PF_QDRANT_GRPC}:6334 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/etl-01 ${PF_ETL01}:8080 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/etl-02 ${PF_ETL02}:8081 >/dev/null 2>&1 & PF_PIDS+=" $!"
  kubectl -n "$NAMESPACE" port-forward svc/etl-03 ${PF_ETL03}:8081 >/dev/null 2>&1 & PF_PIDS+=" $!"

  # Small wait to ensure forwards bind locally
  sleep 2

  echo
  echo "All services are up. Endpoints:" 
  echo "- RabbitMQ AMQP: amqp://localhost:${PF_RMQ_AMQP}"
  echo "- RabbitMQ UI:   http://localhost:${PF_RMQ_MGMT}"
  echo "- Qdrant HTTP:   http://localhost:${PF_QDRANT_HTTP}"
  echo "- Qdrant gRPC:   localhost:${PF_QDRANT_GRPC}"
  echo "- ETL 01 health: http://localhost:${PF_ETL01}/health | /ready | /metrics"
  echo "- ETL 02 health: http://localhost:${PF_ETL02}/health | /ready"
  echo "- ETL 03 health: http://localhost:${PF_ETL03}/health | /ready"
  echo
  echo "Kubernetes namespace: $NAMESPACE"
  kubectl -n "$NAMESPACE" get pods -o wide
  echo
  echo "Press Ctrl+C to stop port-forwards. Cluster and namespace remain until you delete them:"
  echo "  kind delete cluster --name $CLUSTER_NAME"

  # Keep the script running to maintain port-forwards
  while true; do sleep 3600; done
}

main "$@"


