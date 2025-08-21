#!/bin/bash

# Create test mode flag to signal test.sh to override .env settings
TEST_MODE_FLAG_FILE="/tmp/orn-e2e-test-mode"
touch "$TEST_MODE_FLAG_FILE"
echo "🧪 E2E TEST MODE - Local services will be forced"

# Force local Qdrant for E2E testing  
echo "🏠 Using LOCAL QDRANT for testing"
export USE_LOCAL_QDRANT=true
export QDRANT_HOST="127.0.0.1"
export QDRANT_PORT="6333"
export QDRANT_SCHEME="http"
unset QDRANT_URL  # Clear any remote URLs
unset QDRANT_API_KEY  # Clear any remote API keys

# Use production collection names (they'll be isolated in local instance)
echo "📊 Using production collection schema on local Qdrant"
export QDRANT_FRAMES_COLLECTION="watched_frames"  
export QDRANT_VIDEO_COLLECTION="watched_videos"
echo "🔒 Using collections: $QDRANT_FRAMES_COLLECTION, $QDRANT_VIDEO_COLLECTION"

# Clean up flag file on exit
trap 'rm -f "$TEST_MODE_FLAG_FILE"' EXIT

bash test/test.sh
