#!/bin/bash

# Test script for video-cropper ETL with Docker
# Builds the image and processes the 3 test messages

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo -e "${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║         VIDEO CROPPER ETL - DOCKER TEST SUITE                ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""

# Step 1: Build Docker image
echo -e "${YELLOW}[Step 1/3] Building Docker image...${NC}"
cd "$PROJECT_DIR"

IMAGE_NAME="video-cropper-etl:test"

# Check if image exists and is recent (less than 1 hour old)
if docker images --format "{{.Repository}}:{{.Tag}}" | grep -q "^${IMAGE_NAME}$"; then
    IMAGE_AGE=$(docker inspect -f '{{.Created}}' "$IMAGE_NAME" 2>/dev/null)
    if [ -n "$IMAGE_AGE" ]; then
        IMAGE_TIMESTAMP=$(date -d "$IMAGE_AGE" +%s 2>/dev/null || echo 0)
        CURRENT_TIMESTAMP=$(date +%s)
        AGE_SECONDS=$((CURRENT_TIMESTAMP - IMAGE_TIMESTAMP))
        
        if [ $AGE_SECONDS -lt 3600 ]; then
            echo -e "${GREEN}  ✓ Using existing image (built $(($AGE_SECONDS / 60)) minutes ago)${NC}"
        else
            echo "  Rebuilding image (existing image is $(($AGE_SECONDS / 3600)) hours old)..."
            docker build -f docker/Dockerfile.test -t "$IMAGE_NAME" .
        fi
    fi
else
    echo "  Building new image..."
    docker build -f docker/Dockerfile.test -t "$IMAGE_NAME" .
fi

echo -e "${GREEN}  ✓ Docker image ready: $IMAGE_NAME${NC}\n"

# Step 2: Verify test messages exist
echo -e "${YELLOW}[Step 2/3] Verifying test data...${NC}"
TEST_FILE="$PROJECT_DIR/tests/test_messages.json"

if [ ! -f "$TEST_FILE" ]; then
    echo -e "${RED}  ✗ Test file not found: $TEST_FILE${NC}"
    exit 1
fi

MESSAGE_COUNT=$(jq '. | length' "$TEST_FILE" 2>/dev/null || echo 0)
echo -e "${GREEN}  ✓ Found $MESSAGE_COUNT test messages${NC}"

# Display test messages
echo -e "${BLUE}  Test messages:${NC}"
jq -r '.[] | "    - Platform: \(.platform), Code: \(.code)"' "$TEST_FILE"
echo ""

# Step 3: Run test with Docker container
echo -e "${YELLOW}[Step 3/3] Running test processor...${NC}"

# Clean up any existing test container
docker rm -f video-cropper-test 2>/dev/null || true

# Run the test
echo -e "${BLUE}  Starting container...${NC}"
docker run -d \
    --name video-cropper-test \
    -v "$PROJECT_DIR/tests:/app/tests:ro" \
    -v "$PROJECT_DIR/src/services/health_server.py:/app/health_server.py:ro" \
    -p 8080:8080 \
    "$IMAGE_NAME" \
    python /app/tests/test_processor.py

# Wait for container to start
sleep 2

# Follow logs
echo -e "${BLUE}  Processing messages...${NC}\n"
docker logs -f video-cropper-test &
LOG_PID=$!

# Wait for processing to complete (approximately 15 seconds)
sleep 15

# Test health endpoints
echo -e "\n${YELLOW}Testing health endpoints...${NC}"

echo -n "  Health check: "
if curl -s http://localhost:8080/health | jq -e '.status == "healthy"' > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Healthy${NC}"
else
    echo -e "${RED}✗ Not healthy${NC}"
fi

echo -n "  Readiness: "
if curl -s http://localhost:8080/ready | jq -e '.status == "ready"' > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Ready${NC}"
else
    echo -e "${RED}✗ Not ready${NC}"
fi

echo -n "  Metrics: "
METRICS=$(curl -s http://localhost:8080/metrics 2>/dev/null)
if [ -n "$METRICS" ]; then
    PROCESSED=$(echo "$METRICS" | grep "^video_cropper_processed_total" | awk '{print $2}')
    FAILED=$(echo "$METRICS" | grep "^video_cropper_failed_total" | awk '{print $2}')
    echo -e "${GREEN}✓ Processed: $PROCESSED, Failed: $FAILED${NC}"
else
    echo -e "${RED}✗ Metrics unavailable${NC}"
fi

# Get final status
echo -e "\n${YELLOW}Final status:${NC}"
STATUS=$(curl -s http://localhost:8080/status 2>/dev/null)
if [ -n "$STATUS" ]; then
    echo "$STATUS" | jq -r '
        "  State: \(.state)",
        "  Processed: \(.processed_videos)",
        "  Failed: \(.failed_videos)",
        "  Uptime: \(.uptime_seconds | tonumber | floor)s"
    '
fi

# Wait for health server to finish
sleep 5

# Stop following logs
kill $LOG_PID 2>/dev/null || true

# Cleanup
echo -e "\n${YELLOW}Cleaning up...${NC}"
docker stop video-cropper-test 2>/dev/null || true
docker rm video-cropper-test 2>/dev/null || true

echo -e "\n${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║                    TEST COMPLETED                           ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"

echo -e "\n${BLUE}To run the production image:${NC}"
echo "  docker run -d \\"
echo "    --name video-cropper \\"
echo "    --env-file .env \\"
echo "    -p 8080:8080 \\"
echo "    $IMAGE_NAME"
