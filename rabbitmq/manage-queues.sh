#!/bin/bash

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default parameters
HOST=${1:-localhost}
PORT=${2:-15672}
USER=${3:-etl_e2e_user}
PASS=${4:-etl_e2e_pass_123}
ACTION=${5:-setup}

QUEUES_CONFIG="config.json"
BASE_URL="http://$HOST:$PORT/api"

# Function to wait for RabbitMQ to be ready
wait_for_rabbitmq() {
    echo -e "${YELLOW}⏳ Waiting for RabbitMQ Management API to be ready...${NC}"
    
    local max_attempts=60
    local attempt=1
    
    while [ $attempt -le $max_attempts ]; do
        if curl -s -u "$USER:$PASS" "$BASE_URL/overview" > /dev/null 2>&1; then
            echo -e "${GREEN}✅ RabbitMQ is ready!${NC}"
            return 0
        fi
        
        echo -n "."
        sleep 2
        attempt=$((attempt + 1))
    done
    
    echo -e "${RED}❌ RabbitMQ failed to start within $((max_attempts * 2)) seconds${NC}"
    return 1
}

# Function to create user
create_user() {
    local username=$(jq -r '.user.username' $QUEUES_CONFIG)
    local password=$(jq -r '.user.password' $QUEUES_CONFIG)
    local tags=$(jq -r '.user.tags' $QUEUES_CONFIG)
    
    echo -e "${YELLOW}👤 Creating user: $username${NC}"
    
    # Create user
    curl -s -u "$USER:$PASS" -X PUT "$BASE_URL/users/$username" \
        -H "Content-Type: application/json" \
        -d "{\"password\":\"$password\",\"tags\":\"$tags\"}" > /dev/null
    
    # Set permissions
    local vhost=$(jq -r '.user.permissions.vhost' $QUEUES_CONFIG)
    local configure=$(jq -r '.user.permissions.configure' $QUEUES_CONFIG)
    local write=$(jq -r '.user.permissions.write' $QUEUES_CONFIG)
    local read=$(jq -r '.user.permissions.read' $QUEUES_CONFIG)
    
    curl -s -u "$USER:$PASS" -X PUT "$BASE_URL/permissions/$vhost/$username" \
        -H "Content-Type: application/json" \
        -d "{\"configure\":\"$configure\",\"write\":\"$write\",\"read\":\"$read\"}" > /dev/null
    
    echo -e "${GREEN}✅ User $username created with permissions${NC}"
}

# Function to create exchanges
create_exchanges() {
    echo -e "${YELLOW}🔄 Creating exchanges...${NC}"
    
    jq -c '.exchanges[]' $QUEUES_CONFIG | while read exchange; do
        local name=$(echo $exchange | jq -r '.name')
        local type=$(echo $exchange | jq -r '.type')
        local durable=$(echo $exchange | jq -r '.durable')
        local auto_delete=$(echo $exchange | jq -r '.auto_delete')
        local internal=$(echo $exchange | jq -r '.internal')
        
        echo "  Creating exchange: $name"
        curl -s -u "$USER:$PASS" -X PUT "$BASE_URL/exchanges/%2F/$name" \
            -H "Content-Type: application/json" \
            -d "{\"type\":\"$type\",\"durable\":$durable,\"auto_delete\":$auto_delete,\"internal\":$internal}" > /dev/null
    done
    
    echo -e "${GREEN}✅ Exchanges created${NC}"
}

# Function to create queues
create_queues() {
    echo -e "${YELLOW}📥 Creating queues...${NC}"
    
    jq -c '.queues[]' $QUEUES_CONFIG | while read queue; do
        local name=$(echo $queue | jq -r '.name')
        local durable=$(echo $queue | jq -r '.durable')
        local auto_delete=$(echo $queue | jq -r '.auto_delete')
        local exclusive=$(echo $queue | jq -r '.exclusive')
        local arguments=$(echo $queue | jq -c '.arguments')
        
        echo "  Creating queue: $name"
        curl -s -u "$USER:$PASS" -X PUT "$BASE_URL/queues/%2F/$name" \
            -H "Content-Type: application/json" \
            -d "{\"durable\":$durable,\"auto_delete\":$auto_delete,\"exclusive\":$exclusive,\"arguments\":$arguments}" > /dev/null
    done
    
    echo -e "${GREEN}✅ Queues created${NC}"
}

# Function to create bindings
create_bindings() {
    echo -e "${YELLOW}🔗 Creating bindings...${NC}"
    
    jq -c '.bindings[]' $QUEUES_CONFIG | while read binding; do
        local source=$(echo $binding | jq -r '.source')
        local destination=$(echo $binding | jq -r '.destination')
        local destination_type=$(echo $binding | jq -r '.destination_type')
        local routing_key=$(echo $binding | jq -r '.routing_key')
        
        echo "  Binding: $source -> $destination ($routing_key)"
        curl -s -u "$USER:$PASS" -X POST "$BASE_URL/bindings/%2F/e/$source/$destination_type/$destination" \
            -H "Content-Type: application/json" \
            -d "{\"routing_key\":\"$routing_key\"}" > /dev/null
    done
    
    echo -e "${GREEN}✅ Bindings created${NC}"
}

# Function to purge all queues
purge_queues() {
    echo -e "${YELLOW}🧹 Purging all queues...${NC}"
    
    jq -r '.queues[].name' $QUEUES_CONFIG | while read queue_name; do
        echo "  Purging queue: $queue_name"
        curl -s -u "$USER:$PASS" -X DELETE "$BASE_URL/queues/%2F/$queue_name/contents" > /dev/null 2>&1 || true
    done
    
    echo -e "${GREEN}✅ All queues purged${NC}"
}

# Function to delete all queues and exchanges
cleanup_all() {
    echo -e "${YELLOW}🗑️ Cleaning up all queues and exchanges...${NC}"
    
    # Delete bindings first (they get deleted automatically when queues/exchanges are deleted)
    
    # Delete queues
    jq -r '.queues[].name' $QUEUES_CONFIG | while read queue_name; do
        echo "  Deleting queue: $queue_name"
        curl -s -u "$USER:$PASS" -X DELETE "$BASE_URL/queues/%2F/$queue_name" > /dev/null 2>&1 || true
    done
    
    # Delete exchanges
    jq -r '.exchanges[].name' $QUEUES_CONFIG | while read exchange_name; do
        echo "  Deleting exchange: $exchange_name"
        curl -s -u "$USER:$PASS" -X DELETE "$BASE_URL/exchanges/%2F/$exchange_name" > /dev/null 2>&1 || true
    done
    
    echo -e "${GREEN}✅ Cleanup complete${NC}"
}

# Function to verify setup
verify_setup() {
    echo -e "${YELLOW}🔍 Verifying RabbitMQ setup...${NC}"
    
    local all_good=true
    
    # Check exchanges
    echo "Checking exchanges..."
    jq -r '.exchanges[].name' $QUEUES_CONFIG | while read exchange_name; do
        if curl -s -u "$USER:$PASS" "$BASE_URL/exchanges/%2F/$exchange_name" > /dev/null 2>&1; then
            echo "  ✅ Exchange: $exchange_name"
        else
            echo "  ❌ Exchange missing: $exchange_name"
            all_good=false
        fi
    done
    
    # Check queues
    echo "Checking queues..."
    jq -r '.queues[].name' $QUEUES_CONFIG | while read queue_name; do
        if curl -s -u "$USER:$PASS" "$BASE_URL/queues/%2F/$queue_name" > /dev/null 2>&1; then
            echo "  ✅ Queue: $queue_name"
        else
            echo "  ❌ Queue missing: $queue_name"
            all_good=false
        fi
    done
    
    if [ "$all_good" = true ]; then
        echo -e "${GREEN}✅ All queues and exchanges are properly configured!${NC}"
    else
        echo -e "${RED}❌ Some components are missing${NC}"
        return 1
    fi
}

# Main execution
case "$ACTION" in
    "setup")
        wait_for_rabbitmq
        if [ "$USER" = "guest" ]; then
            echo -e "${YELLOW}ℹ️ Using default guest user for setup${NC}"
        else
            create_user
        fi
        create_exchanges
        create_queues  
        create_bindings
        verify_setup
        ;;
    "purge")
        wait_for_rabbitmq
        purge_queues
        ;;
    "cleanup")
        wait_for_rabbitmq
        cleanup_all
        ;;
    "verify")
        wait_for_rabbitmq
        verify_setup
        ;;
    *)
        echo "Usage: $0 [HOST] [PORT] [USER] [PASS] [ACTION]"
        echo "Actions: setup, purge, cleanup, verify"
        exit 1
        ;;
esac
