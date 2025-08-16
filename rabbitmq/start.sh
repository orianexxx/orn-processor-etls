#!/bin/bash

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default mode
MODE=${1:-docker}

print_help() {
    echo -e "${BLUE}🐰 RabbitMQ Setup Script${NC}"
    echo ""
    echo "Usage: $0 [MODE]"
    echo ""
    echo "Modes:"
    echo "  docker     - Start with Docker Compose (default, fastest)"
    echo "  k8s        - Start with Kubernetes/Helm (production-like)"
    echo "  help       - Show this help"
    echo ""
    echo "Examples:"
    echo "  $0              # Start with Docker Compose"
    echo "  $0 docker       # Start with Docker Compose"
    echo "  $0 k8s          # Start with Kubernetes"
    echo ""
}

setup_queues() {
    local host=$1
    local port=$2
    local user=$3
    local pass=$4
    
    echo -e "${YELLOW}🔧 Setting up ETL queues and exchanges...${NC}"
    
    # Check if config.json exists
    if [ ! -f "config.json" ]; then
        echo -e "${RED}❌ config.json not found!${NC}"
        return 1
    fi
    
    # Check if jq is available
    if ! command -v jq &> /dev/null; then
        echo -e "${RED}❌ jq is required but not installed. Please install jq first.${NC}"
        echo "  Ubuntu/Debian: sudo apt-get install jq"
        echo "  macOS: brew install jq"
        return 1
    fi
    
    # Use our comprehensive queue management script
    ./manage-queues.sh "$host" $((port + 10000)) "$user" "$pass" "setup"
}

start_docker() {
    echo -e "${GREEN}🐳 Starting RabbitMQ with Docker Compose...${NC}"
    
    # Check if Docker is running
    if ! docker info > /dev/null 2>&1; then
        echo -e "${RED}❌ Docker is not running. Please start Docker first.${NC}"
        exit 1
    fi
    
    # Check if container already exists and remove it
    if docker ps -a | grep -q "orn-rabbitmq"; then
        echo -e "${YELLOW}🔄 Removing existing RabbitMQ container...${NC}"
        docker stop orn-rabbitmq 2>/dev/null || true
        docker rm orn-rabbitmq 2>/dev/null || true
    fi
    
    # Create network if it doesn't exist
    if ! docker network ls | grep -q "orn-shared-net"; then
        echo -e "${YELLOW}🌐 Creating shared network...${NC}"
        docker network create orn-shared-net 2>/dev/null || true
    fi
    
    # Start RabbitMQ
    docker compose up -d
    
    echo -e "${YELLOW}⏳ Waiting for RabbitMQ to start...${NC}"
    sleep 10
    
    # Setup queues
    setup_queues "localhost" 5672 "etl_e2e_user" "etl_e2e_pass_123"
    
    echo -e "${GREEN}🎉 RabbitMQ is ready!${NC}"
    echo -e "${BLUE}📋 Connection Details:${NC}"
    echo "  AMQP: localhost:5672"
    echo "  Management UI: http://localhost:15672"
    echo "  Username: etl_e2e_user"
    echo "  Password: etl_e2e_pass_123"
    echo ""
    echo -e "${BLUE}🔌 Environment Variables for ETLs:${NC}"
    echo "  export RABBITMQ_HOST=localhost"
    echo "  export RABBITMQ_PORT=5672"
    echo "  export RABBITMQ_USERNAME=etl_e2e_user"
    echo "  export RABBITMQ_PASSWORD=etl_e2e_pass_123"
    echo ""
    echo -e "${BLUE}📁 Available Queues:${NC}"
    echo "  - video-cropper.q (ETL 01)"
    echo "  - video-to-frames.q (ETL 02)" 
    echo "  - frames-to-embeddings.q (ETL 03)"
    echo ""
    echo -e "${BLUE}🔄 Available Exchanges:${NC}"
    echo "  - video-to-frames.qx (next queue for ETL 01)"
    echo "  - frames-to-embeddings.qx (next queue for ETL 02)"
    echo "  - video-cropper.dlx, video-to-frames.dlx, frames-to-embeddings.dlx (dead letter)"
}

start_k8s() {
    echo -e "${GREEN}☸️  Starting RabbitMQ with Kubernetes/Helm...${NC}"
    
    # Check if kubectl and helm are available
    if ! command -v kubectl &> /dev/null; then
        echo -e "${RED}❌ kubectl is not installed.${NC}"
        exit 1
    fi
    
    if ! command -v helm &> /dev/null; then
        echo -e "${RED}❌ Helm is not installed.${NC}"
        exit 1
    fi
    
    # Check if cluster is running, if not try to start kind
    if ! kubectl cluster-info &> /dev/null; then
        echo -e "${YELLOW}🔧 No Kubernetes cluster found. Attempting to start Kind...${NC}"
        
        if command -v kind &> /dev/null; then
            # Check if orn-local cluster exists
            if ! kind get clusters | grep -q "orn-local"; then
                echo "Creating Kind cluster 'orn-local'..."
                kind create cluster --name orn-local
            else
                echo "Starting existing Kind cluster 'orn-local'..."
                # Kind clusters auto-start when Docker starts, but let's make sure
                docker start orn-local-control-plane 2>/dev/null || true
            fi
            
            # Wait a bit for cluster to be ready
            sleep 5
        else
            echo -e "${RED}❌ No Kubernetes cluster available and Kind not installed.${NC}"
            echo "Please start your cluster or install Kind: https://kind.sigs.k8s.io/docs/user/quick-start/"
            exit 1
        fi
    fi
    
    # Deploy with Helm directly
    echo -e "${YELLOW}📦 Adding Bitnami Helm repository...${NC}"
    helm repo add bitnami https://charts.bitnami.com/bitnami || true
    helm repo update
    
    echo -e "${YELLOW}🔧 Creating namespace: processor${NC}"
    kubectl create namespace processor --dry-run=client -o yaml | kubectl apply -f - --validate=false
    
    echo -e "${YELLOW}🚀 Deploying RabbitMQ...${NC}"
    helm upgrade --install orn-rabbitmq bitnami/rabbitmq \
        --namespace processor \
        --values values.yaml \
        --wait \
        --timeout 10m \
        --disable-openapi-validation
    
    echo -e "${YELLOW}⏳ Waiting for RabbitMQ to be ready...${NC}"
    kubectl wait --for=condition=ready pod -l app.kubernetes.io/name=rabbitmq -n processor --timeout=300s
    
    # Port forward for queue setup
    echo -e "${YELLOW}🔧 Setting up port forwarding for queue creation...${NC}"
    kubectl port-forward -n processor svc/orn-rabbitmq 15672:15672 &
    PF_PID=$!
    sleep 5
    
    # Setup queues
    setup_queues "localhost" 5672 "etl_e2e_user" "etl_e2e_pass_123"
    
    # Kill port forward
    kill $PF_PID 2>/dev/null || true
    
    echo -e "${GREEN}🎉 RabbitMQ is ready on Kubernetes!${NC}"
    echo -e "${BLUE}📋 Connection Details:${NC}"
    echo "  Service: orn-rabbitmq.processor.svc.cluster.local:5672"
    echo "  Username: etl_e2e_user"
    echo "  Password: etl_e2e_pass_123"
    echo ""
    echo -e "${BLUE}🌐 To access locally:${NC}"
    echo "  kubectl port-forward -n processor svc/orn-rabbitmq 5672:5672    # AMQP"
    echo "  kubectl port-forward -n processor svc/orn-rabbitmq 15672:15672  # Management UI"
    echo ""
    echo -e "${BLUE}🔌 Environment Variables for ETLs:${NC}"
    echo "  export RABBITMQ_HOST=orn-rabbitmq.processor.svc.cluster.local"
    echo "  export RABBITMQ_PORT=5672"
    echo "  export RABBITMQ_USERNAME=etl_e2e_user"
    echo "  export RABBITMQ_PASSWORD=etl_e2e_pass_123"
}

# Main script
case "$MODE" in
    "docker")
        start_docker
        ;;
    "k8s")
        start_k8s
        ;;
    "help"|"-h"|"--help")
        print_help
        ;;
    *)
        echo -e "${RED}❌ Unknown mode: $MODE${NC}"
        echo ""
        print_help
        exit 1
        ;;
esac

echo -e "${GREEN}🚀 Setup complete! Your ETLs are ready to test.${NC}"
