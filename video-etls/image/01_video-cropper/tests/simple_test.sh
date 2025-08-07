#!/bin/bash

# Simple local test for video-cropper ETL
# Builds Docker image and simulates processing test messages

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Get directories
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo -e "${GREEN}=== Video Cropper ETL - Simple Local Test ===${NC}"
echo -e "Project: $PROJECT_DIR\n"

# Step 1: Build Docker image
echo -e "${YELLOW}[1/3] Building Docker image...${NC}"
cd "$PROJECT_DIR"

# First, let's check if FFmpeg is needed in the image
echo "Creating test Dockerfile..."
cat > docker/Dockerfile.test << 'EOF'
# Use the official Python image as a parent image
FROM python:3.11-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Set the working directory in the container
WORKDIR /app

# Install system dependencies including FFmpeg
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements if exists, otherwise install basic dependencies
COPY requirements.txt* ./

# Install Python dependencies
RUN if [ -f requirements.txt ]; then pip install -r requirements.txt; fi && \
    pip install requests boto3 pika

# Copy the application code
COPY . .

# Expose health check port
EXPOSE 8080

# Default command
CMD ["python", "test/simple_processor.py"]
EOF

# Build the test image
docker build -f docker/Dockerfile.test -t video-cropper-test:latest .

echo -e "${GREEN}✓ Docker image built${NC}\n"

# Step 2: Create a simple message processor
echo -e "${YELLOW}[2/3] Creating test processor...${NC}"

cat > "$PROJECT_DIR/test/simple_processor.py" << 'PYTHON_CODE'
#!/usr/bin/env python3
"""
Simple message processor for testing video-cropper ETL.
Simulates processing the test messages without external dependencies.
"""

import json
import sys
import time
from pathlib import Path
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Try to import health server if available
try:
    from health_server import HealthCheckServer
    has_health_server = True
except ImportError:
    print("Health server not available, skipping health checks")
    has_health_server = False


def process_instagram_video(code: str, platform: str = "instagram"):
    """Simulate processing an Instagram video."""
    print(f"[{datetime.now().isoformat()}] Processing {platform} video: {code}")
    
    steps = [
        ("Fetching video metadata", 0.5),
        ("Downloading video", 1.0),
        ("Detecting borders", 0.5),
        ("Cropping video", 1.5),
        ("Optimizing output", 0.5),
        ("Uploading to S3", 0.5),
    ]
    
    for step, duration in steps:
        print(f"  → {step}...")
        time.sleep(duration)
    
    print(f"  ✓ Successfully processed {code}")
    return True


def main():
    """Main entry point for test processor."""
    print("=" * 60)
    print("Video Cropper ETL - Test Message Processor")
    print("=" * 60)
    
    # Start health server if available
    health_server = None
    if has_health_server:
        health_server = HealthCheckServer(port=8080)
        health_server.start()
        health_server.set_ready(True)
        print("Health server started on port 8080")
    
    # Load test messages
    test_file = Path(__file__).parent / "test_messages.json"
    print(f"\nLoading test messages from: {test_file}")
    
    try:
        with open(test_file, 'r') as f:
            messages = json.load(f)
        print(f"Found {len(messages)} test messages\n")
    except FileNotFoundError:
        print("ERROR: test_messages.json not found!")
        sys.exit(1)
    
    # Process each message
    successful = 0
    failed = 0
    
    for i, message in enumerate(messages, 1):
        print(f"\n--- Message {i}/{len(messages)} ---")
        
        try:
            platform = message.get("platform", "unknown")
            code = message.get("code", "unknown")
            
            if health_server:
                health_server.set_processing(f"{code}.mp4")
            
            start_time = time.time()
            success = process_instagram_video(code, platform)
            processing_time = time.time() - start_time
            
            if success:
                successful += 1
                if health_server:
                    health_server.record_success(processing_time)
            else:
                failed += 1
                if health_server:
                    health_server.record_failure()
                    
        except Exception as e:
            print(f"  ✗ Error processing message: {e}")
            failed += 1
            if health_server:
                health_server.record_failure()
        
        finally:
            if health_server:
                health_server.set_processing(None)
    
    # Print summary
    print("\n" + "=" * 60)
    print("PROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total messages: {len(messages)}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"Success rate: {(successful/len(messages)*100):.1f}%")
    
    if health_server:
        metrics = health_server.get_metrics()
        print(f"\nHealth Metrics:")
        print(f"  - Processed: {metrics['processed_videos']}")
        print(f"  - Failed: {metrics['failed_videos']}")
        print(f"  - Avg processing time: {metrics['average_processing_time']:.2f}s")
        print(f"  - Uptime: {metrics['uptime_seconds']:.1f}s")
        
        # Keep server running for a bit to allow endpoint testing
        print("\nHealth endpoints available for 10 seconds:")
        print("  - http://localhost:8080/health")
        print("  - http://localhost:8080/ready")
        print("  - http://localhost:8080/metrics")
        print("  - http://localhost:8080/status")
        time.sleep(10)
        
        health_server.stop()
    
    print("\n✓ Test completed successfully")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
PYTHON_CODE

chmod +x "$PROJECT_DIR/test/simple_processor.py"
echo -e "${GREEN}✓ Test processor created${NC}\n"

# Step 3: Run the test
echo -e "${YELLOW}[3/3] Running test with messages...${NC}"

# Run in Docker container
docker run --rm \
    -v "$PROJECT_DIR/test:/app/test:ro" \
    -v "$PROJECT_DIR/health_server.py:/app/health_server.py:ro" \
    -p 8080:8080 \
    --name video-cropper-test-run \
    video-cropper-test:latest

echo -e "\n${GREEN}=== Test execution completed ===${NC}"

# Optional: Test health endpoints if container is still running
echo -e "\n${BLUE}Testing health endpoints (if available)...${NC}"
curl -s http://localhost:8080/health 2>/dev/null && echo "" || echo "Health endpoint not available"

echo -e "\n${GREEN}Done!${NC}"
