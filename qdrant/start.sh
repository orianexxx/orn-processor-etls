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
    echo -e "${BLUE}🔍 Qdrant Vector Database Setup Script${NC}"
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

setup_collections() {
    local host=$1
    local port=$2
    
    echo -e "${YELLOW}🔧 Setting up ETL collections...${NC}"
    
    # Check if collection JSON files exist
    if [ ! -f "watched_frames.json" ] || [ ! -f "watched_videos.json" ]; then
        echo -e "${RED}❌ Collection JSON files not found!${NC}"
        echo "Expected: watched_frames.json, watched_videos.json"
        return 1
    fi
    
    # Check if jq is available
    if ! command -v jq &> /dev/null; then
        echo -e "${RED}❌ jq is required but not installed. Please install jq first.${NC}"
        echo "  Ubuntu/Debian: sudo apt-get install jq"
        echo "  macOS: brew install jq"
        return 1
    fi
    
    # Wait for Qdrant to be ready
    echo -e "${YELLOW}⏳ Waiting for Qdrant to be ready...${NC}"
    local max_attempts=30
    local attempt=1
    
    while [ $attempt -le $max_attempts ]; do
        if curl -s "http://${host}:${port}/health" > /dev/null 2>&1; then
            echo -e "${GREEN}✅ Qdrant is ready!${NC}"
            break
        fi
        
        if [ $attempt -eq $max_attempts ]; then
            echo -e "${RED}❌ Qdrant failed to start after 30 seconds${NC}"
            return 1
        fi
        
        echo "   Attempt $attempt/$max_attempts..."
        sleep 1
        ((attempt++))
    done
    
    # Create collections using our collection setup function
    echo -e "${YELLOW}📦 Creating collections...${NC}"
    create_collections_local "$host" "$port"
}

create_collections_local() {
    local host=$1
    local port=$2
    local base_url="http://${host}:${port}"
    
    echo "   🔗 Connecting to Qdrant at $base_url..."
    
    # Function to create a collection from JSON
    create_collection_from_json() {
        local json_file="$1"
        
        echo ""
        echo "   📦 Processing collection: $json_file"
        
        # Extract configuration from JSON using jq
        local collection_name=$(jq -r '.collection_name' "$json_file")
        local shards=$(jq -r '.shards // 1' "$json_file")
        local vector_size=$(jq -r '.vector_params.size' "$json_file")
        local distance=$(jq -r '.vector_params.distance' "$json_file")
        
        echo "      Collection: $collection_name"
        echo "      Shards: $shards"
        echo "      Vector size: $vector_size"
        echo "      Distance: $distance"
        
        # Check if collection exists
        local status_code=$(curl -s -o /dev/null -w "%{http_code}" "$base_url/collections/$collection_name")
        
        if [ "$status_code" = "404" ]; then
            echo "   ➕ Creating collection '$collection_name'..."
            
            # Create collection
            local create_response=$(curl -s -X PUT "$base_url/collections/$collection_name" \
                -H "Content-Type: application/json" \
                -d "{
                    \"vectors\": {
                        \"size\": $vector_size,
                        \"distance\": \"$distance\"
                    },
                    \"shard_number\": $shards,
                    \"replication_factor\": 1
                }")
            
            if echo "$create_response" | jq -e '.status == "ok"' > /dev/null; then
                echo "      ✅ Collection '$collection_name' created successfully"
            else
                echo "      ❌ Failed to create collection '$collection_name'"
                echo "      Response: $create_response"
                return 1
            fi
        else
            echo "   ✅ Collection '$collection_name' already exists"
        fi
        
        # Create payload indexes
        echo "   🔍 Setting up payload indexes..."
        jq -r '.payload_indexes[]? | "\\(.field_name) \\(.field_schema)"' "$json_file" 2>/dev/null | while IFS=' ' read -r field_name field_schema; do
            if [ -n "$field_name" ] && [ "$field_name" != "null" ]; then
                echo "      ➕ Creating payload index for '$field_name' ($field_schema)..."
                local index_response=$(curl -s -X PUT "$base_url/collections/$collection_name/index" \
                    -H "Content-Type: application/json" \
                    -d "{
                        \"field_name\": \"$field_name\",
                        \"field_schema\": \"$field_schema\"
                    }")
                
                if echo "$index_response" | jq -e '.status == "ok"' > /dev/null; then
                    echo "         ✅ Index for '$field_name' created"
                else
                    echo "         ⚠️ Index for '$field_name' may already exist"
                fi
            fi
        done
    }
    
    # Create collections
    create_collection_from_json "watched_frames.json"
    create_collection_from_json "watched_videos.json"
    
    echo ""
    echo "   📊 Collection summary:"
    local collections_response=$(curl -s "$base_url/collections")
    echo "$collections_response" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    if 'result' in data and 'collections' in data['result']:
        collections = data['result']['collections']
        print(f'      Total collections: {len(collections)}')
        for collection in collections:
            name = collection['name']
            print(f'      - {name}')
    else:
        print('      Could not parse collections response')
except Exception as e:
    print(f'      Error parsing response: {e}')
"
}

start_docker() {
    echo -e "${GREEN}🐳 Starting Qdrant with Docker Compose...${NC}"
    
    # Check if Docker is running
    if ! docker info > /dev/null 2>&1; then
        echo -e "${RED}❌ Docker is not running. Please start Docker first.${NC}"
        exit 1
    fi
    
    # Check if container already exists and remove it
    if docker ps -a | grep -q "orn-qdrant"; then
        echo -e "${YELLOW}🔄 Removing existing Qdrant container...${NC}"
        docker stop orn-qdrant 2>/dev/null || true
        docker rm orn-qdrant 2>/dev/null || true
    fi
    
    # Create network if it doesn't exist
    if ! docker network ls | grep -q "orn-shared-net"; then
        echo -e "${YELLOW}🌐 Creating shared network...${NC}"
        docker network create orn-shared-net 2>/dev/null || true
    fi
    
    # Start Qdrant
    echo -e "${YELLOW}🚀 Starting Qdrant container...${NC}"
    docker compose up -d
    
    # Setup collections
    setup_collections "localhost" 6333
    
    echo -e "${GREEN}🎉 Qdrant is ready!${NC}"
    echo -e "${BLUE}📋 Connection Details:${NC}"
    echo "  HTTP API: localhost:6333"
    echo "  gRPC API: localhost:6334"
    echo "  Health: http://localhost:6333/health"
    echo "  Dashboard: http://localhost:6333/dashboard"
    echo ""
    echo -e "${BLUE}🔌 Environment Variables for ETLs:${NC}"
    echo "  export QDRANT_HOST=localhost"
    echo "  export QDRANT_PORT=6333"
    echo "  export QDRANT_SCHEME=http"
    echo "  export USE_LOCAL_QDRANT=true"
    echo ""
    echo -e "${BLUE}📁 Available Collections:${NC}"
    echo "  - watched_frames (512D vectors for frame embeddings)"
    echo "  - watched_videos (512D vectors for video metadata)"
    echo ""
    echo -e "${BLUE}🎯 Collection Usage:${NC}"
    echo "  watched_frames: Frame-level embeddings from video content"
    echo "  watched_videos: Video-level metadata and aggregated info"
    echo ""
    echo -e "${BLUE}🔍 Quick Test:${NC}"
    echo "  curl http://localhost:6333/collections"
    echo "  curl http://localhost:6333/collections/watched_frames"
}

start_k8s() {
    echo -e "${GREEN}☸️  Starting Qdrant with Kubernetes/Helm...${NC}"
    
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
    
    # Deploy with Helm using Bitnami Qdrant chart
    echo -e "${YELLOW}📦 Adding Qdrant Helm repository...${NC}"
    helm repo add qdrant https://qdrant.github.io/qdrant-helm || true
    helm repo update
    
    echo -e "${YELLOW}🔧 Creating namespace: processor${NC}"
    kubectl create namespace processor --dry-run=client -o yaml | kubectl apply -f - --validate=false
    
    echo -e "${YELLOW}🚀 Deploying Qdrant...${NC}"
    
    # Create values.yaml for Qdrant
    cat > /tmp/qdrant-values.yaml << EOF
# Qdrant Helm values for ORN ETL processing
image:
  tag: "latest"

service:
  type: ClusterIP
  port: 6333
  grpcPort: 6334

persistence:
  enabled: true
  storageClass: "standard"
  size: 10Gi

resources:
  requests:
    cpu: 100m
    memory: 512Mi
  limits:
    cpu: 1000m
    memory: 2Gi

config:
  cluster:
    enabled: false
  telemetry_disabled: true
EOF
    
    helm upgrade --install orn-qdrant qdrant/qdrant \
        --namespace processor \
        --values /tmp/qdrant-values.yaml \
        --wait \
        --timeout 10m
    
    echo -e "${YELLOW}⏳ Waiting for Qdrant to be ready...${NC}"
    kubectl wait --for=condition=ready pod -l app.kubernetes.io/name=qdrant -n processor --timeout=300s
    
    # Port forward for collection setup
    echo -e "${YELLOW}🔧 Setting up port forwarding for collection creation...${NC}"
    kubectl port-forward -n processor svc/orn-qdrant 6333:6333 &
    PF_PID=$!
    sleep 5
    
    # Setup collections
    setup_collections "localhost" 6333
    
    # Kill port forward
    kill $PF_PID 2>/dev/null || true
    
    echo -e "${GREEN}🎉 Qdrant is ready on Kubernetes!${NC}"
    echo -e "${BLUE}📋 Connection Details:${NC}"
    echo "  Service: orn-qdrant.processor.svc.cluster.local:6333"
    echo ""
    echo -e "${BLUE}🌐 To access locally:${NC}"
    echo "  kubectl port-forward -n processor svc/orn-qdrant 6333:6333    # HTTP API"
    echo "  kubectl port-forward -n processor svc/orn-qdrant 6334:6334    # gRPC API"
    echo ""
    echo -e "${BLUE}🔌 Environment Variables for ETLs:${NC}"
    echo "  export QDRANT_HOST=orn-qdrant.processor.svc.cluster.local"
    echo "  export QDRANT_PORT=6333"
    echo "  export QDRANT_SCHEME=http"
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

echo -e "${GREEN}🚀 Setup complete! Your vector database is ready for ETL processing.${NC}"
