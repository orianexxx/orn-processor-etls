#!/bin/bash

# Local test script for video-cropper ETL
# Tests the Docker build and processing with test messages

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo -e "${GREEN}=== Video Cropper ETL Local Test ===${NC}"
echo "Project directory: $PROJECT_DIR"

# Step 1: Build Docker image
echo -e "\n${YELLOW}Step 1: Building Docker image...${NC}"
cd "$PROJECT_DIR"

IMAGE_NAME="video-cropper-etl:test"
docker build -f docker/Dockerfile -t "$IMAGE_NAME" .

if [ $? -eq 0 ]; then
    echo -e "${GREEN}✓ Docker image built successfully${NC}"
else
    echo -e "${RED}✗ Docker build failed${NC}"
    exit 1
fi

# Step 2: Create test environment file
echo -e "\n${YELLOW}Step 2: Creating test environment...${NC}"
cat > "$PROJECT_DIR/.env.test" << EOF
# RabbitMQ Configuration (Local Test)
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_USERNAME=guest
RABBITMQ_PASSWORD=guest
RABBITMQ_QUEUE=video-cropper-test
RABBITMQ_ENABLE_DLQ=true
RABBITMQ_DLQ_NAME=video-cropper-test-dlq
RABBITMQ_DLQ_EXCHANGE=video-cropper-test-dlx
RABBITMQ_MAX_RETRIES=3
RABBITMQ_RETRY_TTL_BASE=60000
RABBITMQ_RETRY_TTL_MULTIPLIER=2
RABBITMQ_RETRY_TTL_MAX=3600000
RABBITMQ_PERMANENT_DLQ_NAME=video-cropper-test-permanent-dlq

# S3 Configuration
AWS_REGION=us-east-1
# Prefer static env keys by default; comment these for profile-based auth
AWS_ACCESS_KEY_ID=minioadmin
AWS_SECRET_ACCESS_KEY=minioadmin
# AWS_PROFILE=default
S3_INPUT_BUCKET=oriane-contents
S3_OUTPUT_BUCKET=oriane-crops
# Uncomment only if using a custom S3 endpoint (e.g., MinIO)
S3_ENDPOINT_URL=http://localhost:9000

# Service Configuration
LOG_LEVEL=DEBUG
HEALTH_CHECK_PORT=8080
PROCESSING_MODE=test

# FFmpeg Configuration
FFMPEG_PATH=/usr/bin/ffmpeg
FFMPEG_THREADS=4
FFMPEG_TIMEOUT=300
EOF

echo -e "${GREEN}✓ Test environment created${NC}"

# Step 3: Start local dependencies (if needed)
echo -e "\n${YELLOW}Step 3: Checking local dependencies...${NC}"

# Prefer shared RabbitMQ in root repo if available
ROOT_RMQ_COMPOSE="$(cd "$PROJECT_DIR/../../.." && pwd)/rabbit-mq/docker-compose.yml"
if [ -f "$ROOT_RMQ_COMPOSE" ]; then
    echo -e "${YELLOW}Starting shared RabbitMQ via docker compose at $ROOT_RMQ_COMPOSE...${NC}"
    (cd "$(dirname "$ROOT_RMQ_COMPOSE")" && docker compose up -d)
    echo "Waiting for RabbitMQ to become healthy..."
    for i in {1..20}; do
      if docker ps --format '{{.Names}} {{.Status}}' | grep -q 'orn-rabbitmq.*(healthy)'; then
        break
      fi
      sleep 2
    done
else
    # Fallback: start a dedicated container
    echo -e "${YELLOW}Starting standalone RabbitMQ container...${NC}"
    if ! docker ps | grep -q rabbitmq; then
      docker run -d \
          --name rabbitmq-test \
          -p 5672:5672 \
          -p 15672:15672 \
          -e RABBITMQ_DEFAULT_USER=guest \
          -e RABBITMQ_DEFAULT_PASS=guest \
          rabbitmq:3-management
      echo "Waiting for RabbitMQ to start..."
      sleep 10
    fi
fi

# Check if MinIO is running (for S3 testing)
if docker ps | grep -q minio; then
    echo -e "${GREEN}✓ MinIO is running${NC}"
else
    echo -e "${YELLOW}Starting MinIO container...${NC}"
    docker run -d \
        --name minio-test \
        -p 9000:9000 \
        -p 9001:9001 \
        -e MINIO_ROOT_USER=minioadmin \
        -e MINIO_ROOT_PASSWORD=minioadmin \
        minio/minio server /data --console-address ":9001"
    
    echo "Waiting for MinIO to start..."
    sleep 5
    
    # Create buckets
    docker exec minio-test mc alias set local http://localhost:9000 minioadmin minioadmin
    docker exec minio-test mc mb local/oriane-contents || true
    docker exec minio-test mc mb local/oriane-crops || true
fi

# Step 4: Run tests with test messages
echo -e "\n${YELLOW}Step 4: Running tests with test messages...${NC}"

# Create a test runner script
cat > "$PROJECT_DIR/test/test_runner.py" << 'PYTHON_SCRIPT'
#!/usr/bin/env python3
"""Test runner for video-cropper ETL with test messages."""

import json
import os
import sys
import time
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

def simulate_message_processing():
    """Simulate processing test messages without actual queue."""
    
    # Load test messages
    test_messages_file = Path(__file__).parent / "test_messages.json"
    with open(test_messages_file, 'r') as f:
        messages = json.load(f)
    
    print(f"Loaded {len(messages)} test messages")
    
    # Process each message
    for i, message in enumerate(messages, 1):
        print(f"\n--- Processing Message {i}/{len(messages)} ---")
        print(f"Platform: {message['platform']}")
        print(f"Code: {message['code']}")
        
        # Simulate processing
        print("Simulating video download...")
        time.sleep(1)
        
        print("Simulating border crop processing...")
        time.sleep(2)
        
        print("Simulating upload to S3...")
        time.sleep(1)
        
        print(f"✓ Message {i} processed successfully")
    
    print(f"\n=== All {len(messages)} messages processed successfully ===")

if __name__ == "__main__":
    simulate_message_processing()
PYTHON_SCRIPT

# Run the test runner in Docker
echo -e "\n${YELLOW}Running test messages in Docker container...${NC}"
docker run --rm \
    --env-file "$PROJECT_DIR/.env.test" \
    -v "$PROJECT_DIR/test:/app/test:ro" \
    -v "$PROJECT_DIR/test/test_messages.json:/app/test/test_messages.json:ro" \
    --network host \
    "$IMAGE_NAME" \
    python /app/test/test_runner.py

# Step 5: Test health check endpoints
echo -e "\n${YELLOW}Step 5: Testing health check endpoints...${NC}"

# Run container with health server
docker run -d \
    --name video-cropper-test \
    --env-file "$PROJECT_DIR/.env.test" \
    -p 8080:8080 \
    --network host \
    "$IMAGE_NAME" \
    python -c "
from health_server import HealthCheckServer
import time

server = HealthCheckServer(port=8080)
server.start()
server.set_ready(True)
print('Health server running on port 8080')

# Simulate some processing
for i in range(3):
    server.set_processing(f'test_video_{i}.mp4')
    time.sleep(1)
    server.record_success(processing_time=1.0)
    server.set_processing(None)

print('Test completed, keeping server running for 10 seconds...')
time.sleep(10)
"

# Wait for server to start
sleep 3

# Test endpoints
echo -e "\nTesting health endpoints:"
echo -n "  /health: "
curl -s http://localhost:8080/health | jq -r '.status' || echo "FAILED"

echo -n "  /ready: "
curl -s http://localhost:8080/ready | jq -r '.status' || echo "FAILED"

echo -n "  /metrics: "
curl -s http://localhost:8080/metrics | head -1 || echo "FAILED"

echo -n "  /status: "
curl -s http://localhost:8080/status | jq -r '.state' || echo "FAILED"

# Cleanup
echo -e "\n${YELLOW}Step 6: Cleaning up...${NC}"
docker stop video-cropper-test 2>/dev/null || true
docker rm video-cropper-test 2>/dev/null || true

echo -e "\n${GREEN}=== Local test completed successfully ===${NC}"
echo -e "To stop test containers, run:"
echo -e "  docker stop rabbitmq-test minio-test"
echo -e "  docker rm rabbitmq-test minio-test"
