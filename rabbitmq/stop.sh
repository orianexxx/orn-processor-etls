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
    echo -e "${BLUE}🛑 RabbitMQ Stop Script${NC}"
    echo ""
    echo "Usage: $0 [MODE]"
    echo ""
    echo "Modes:"
    echo "  docker     - Stop Docker Compose (default)"
    echo "  k8s        - Stop Kubernetes deployment"
    echo "  help       - Show this help"
    echo ""
}

stop_docker() {
    echo -e "${YELLOW}🐳 Stopping RabbitMQ Docker Compose...${NC}"
    
    if docker compose ps | grep -q "orn-rabbitmq"; then
        # Purge queues before stopping
        if [ -f "manage-queues.sh" ] && [ -f "config.json" ]; then
            echo -e "${YELLOW}🧹 Purging queues before shutdown...${NC}"
            ./manage-queues.sh "localhost" 15672 "etl_e2e_user" "etl_e2e_pass_123" "purge" || true
        fi
        
        docker compose down
        echo -e "${GREEN}✅ RabbitMQ stopped successfully!${NC}"
    else
        echo -e "${YELLOW}⚠️  RabbitMQ is not running${NC}"
    fi
}

stop_k8s() {
    echo -e "${YELLOW}☸️  Stopping RabbitMQ on Kubernetes...${NC}"
    
    if command -v helm &> /dev/null && helm list -n processor | grep -q orn-rabbitmq; then
        # Purge queues before stopping
        if [ -f "manage-queues.sh" ] && [ -f "config.json" ]; then
            echo -e "${YELLOW}🧹 Purging queues before shutdown...${NC}"
            echo -e "${YELLOW}Setting up port forwarding for queue cleanup...${NC}"
            kubectl port-forward -n processor svc/orn-rabbitmq 15672:15672 &
            PF_PID=$!
            sleep 3
            
            ./manage-queues.sh "localhost" 15672 "etl_e2e_user" "etl_e2e_pass_123" "purge" || true
            
            # Kill port forward
            kill $PF_PID 2>/dev/null || true
        fi
        
        echo "Uninstalling Helm release..."
        helm uninstall orn-rabbitmq --namespace processor
        
        # Check for PVCs and warn user
        if kubectl get pvc --namespace processor 2>/dev/null | grep -q data-orn-rabbitmq; then
            echo -e "${YELLOW}⚠️  Persistent Volume Claims still exist. To delete data permanently:${NC}"
            echo "kubectl delete pvc --namespace processor \$(kubectl get pvc --namespace processor -o name | grep data-orn-rabbitmq)"
        fi
    else
        echo -e "${YELLOW}Removing namespace (this will delete everything)...${NC}"
        kubectl delete namespace processor --ignore-not-found=true
    fi
    
    echo -e "${GREEN}✅ RabbitMQ stopped successfully!${NC}"
}

# Main script
case "$MODE" in
    "docker")
        stop_docker
        ;;
    "k8s")
        stop_k8s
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
