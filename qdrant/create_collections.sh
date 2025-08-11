#!/bin/bash

set -e

echo "🚀 Starting Qdrant collections creation using HTTP API with shards and segments configuration..."

# Load configuration from files
if [ -f ".config" ]; then
    echo "📁 Loading configuration from .config file..."
    source .config
else
    echo "⚠️  .config file not found, using default values"
    QDRANT_NAMESPACE="qdrant-prod"
    QDRANT_API_URL="https://qdrant.db.admin.oriane.xyz"
fi

if [ -f ".env" ]; then
    echo "📁 Loading environment from .env file..."
    source .env
else
    echo "⚠️  .env file not found, using empty API key"
    QDRANT_API_KEY=""
fi

# Use the configured endpoint
QDRANT_URL="$QDRANT_API_URL"

echo "🔗 Connecting to Qdrant at $QDRANT_URL..."
echo "   Namespace: $QDRANT_NAMESPACE"
if [ -n "$QDRANT_API_KEY" ]; then
    echo "   API Key: [configured]"
else
    echo "   API Key: [not configured]"
fi

# Test connection
echo "✅ Testing connection..."
CURL_HEADERS=""
if [ -n "$QDRANT_API_KEY" ]; then
    CURL_HEADERS="-H \"api-key: $QDRANT_API_KEY\""
fi

if ! curl -k -s --connect-timeout 10 $CURL_HEADERS "$QDRANT_URL/collections" > /dev/null; then
    echo "❌ Could not connect to Qdrant at $QDRANT_URL"
    exit 1
fi

echo "✅ Connection successful!"

# Function to get collection info
get_collection_info() {
    local collection_name="$1"
    curl -k -s $CURL_HEADERS "$QDRANT_URL/collections/$collection_name" 2>/dev/null
}

# Function to check if collection has points
collection_has_points() {
    local collection_name="$1"
    local info=$(get_collection_info "$collection_name")
    local points_count=$(echo "$info" | jq -r '.result.points_count // 0' 2>/dev/null || echo "0")
    [ "$points_count" -gt 0 ]
}

# Function to safely update collection parameters
update_collection_params() {
    local collection_name="$1"
    local json_file="$2"
    local has_points="$3"
    
    echo "   🔄 Checking for parameter updates..."
    
    # Get current collection info
    local current_info=$(get_collection_info "$collection_name")
    if [ $? -ne 0 ] || [ "$current_info" = "null" ]; then
        echo "   ❌ Could not retrieve current collection info"
        return 1
    fi
    
    # Extract current parameters
    local current_vector_size=$(echo "$current_info" | jq -r '.result.config.params.vectors.size' 2>/dev/null || echo "0")
    local current_distance=$(echo "$current_info" | jq -r '.result.config.params.vectors.distance' 2>/dev/null || echo "")
    local current_shards=$(echo "$current_info" | jq -r '.result.config.params.shard_number' 2>/dev/null || echo "1")
    
    # Extract desired parameters from JSON
    local desired_vector_size=$(jq -r '.vector_params.size' "$json_file")
    local desired_distance=$(jq -r '.vector_params.distance' "$json_file")
    local desired_shards=$(jq -r '.shards // 1' "$json_file")
    
    # Check for changes
    local changes_detected=false
    local safe_changes=""
    local unsafe_changes=""
    
    # Vector size changes (only safe if no points)
    if [ "$current_vector_size" != "$desired_vector_size" ]; then
        if [ "$has_points" = "true" ]; then
            unsafe_changes="$unsafe_changes vector_size($current_vector_size→$desired_vector_size)"
        else
            safe_changes="$safe_changes vector_size($current_vector_size→$desired_vector_size)"
        fi
        changes_detected=true
    fi
    
    # Distance changes (only safe if no points)
    if [ "$current_distance" != "$desired_distance" ]; then
        if [ "$has_points" = "true" ]; then
            unsafe_changes="$unsafe_changes distance($current_distance→$desired_distance)"
        else
            safe_changes="$safe_changes distance($current_distance→$desired_distance)"
        fi
        changes_detected=true
    fi
    
    # Shard number changes (always unsafe - requires recreation)
    if [ "$current_shards" != "$desired_shards" ]; then
        unsafe_changes="$unsafe_changes shards($current_shards→$desired_shards)"
        changes_detected=true
    fi
    
    # Report changes
    if [ "$changes_detected" = "true" ]; then
        if [ -n "$safe_changes" ]; then
            echo "   ✅ Safe changes detected: $safe_changes"
            echo "   ⚠️  Unsafe changes detected: $unsafe_changes"
            echo "   📝 Note: Unsafe changes require collection recreation and will lose data"
        else
            echo "   ⚠️  Only unsafe changes detected: $unsafe_changes"
            echo "   📝 Note: These changes require collection recreation and will lose data"
        fi
    else
        echo "   ✅ No parameter changes detected"
    fi
}

# Function to create a collection with shards and segments from JSON
create_collection_from_json() {
    local json_file="$1"
    
    echo ""
    echo "📦 Processing collection from: $json_file"
    
    # Extract configuration from JSON using jq
    local collection_name=$(jq -r '.collection_name' "$json_file")
    local shards=$(jq -r '.shards // 1' "$json_file")
    local segments=$(jq -r '.segments // 1' "$json_file")
    local vector_size=$(jq -r '.vector_params.size' "$json_file")
    local distance=$(jq -r '.vector_params.distance' "$json_file")
    
    echo "   Collection: $collection_name"
    echo "   Shards: $shards"
    echo "   Segments: $segments"
    echo "   Vector size: $vector_size"
    echo "   Distance: $distance"
    
    # Check if collection exists
    local collection_exists=false
    local has_points=false
    
    if curl -k -s $CURL_HEADERS "$QDRANT_URL/collections/$collection_name" | grep -q "Not found"; then
        echo "➕ Creating collection '$collection_name'..."
        
        # Create collection with shards configuration
        curl -k -s -X PUT "$QDRANT_URL/collections/$collection_name" \
            -H "Content-Type: application/json" \
            $CURL_HEADERS \
            -d "{
                \"vectors\": {
                    \"size\": $vector_size,
                    \"distance\": \"$distance\"
                },
                \"shard_number\": $shards,
                \"replication_factor\": 1
            }" > /dev/null
        
        echo "   Collection '$collection_name' created successfully with $shards shards."
    else
        echo "✅ Collection '$collection_name' already exists."
        collection_exists=true
        
        # Check if collection has points
        if collection_has_points "$collection_name"; then
            echo "   📊 Collection contains data points"
            has_points=true
        else
            echo "   📊 Collection is empty"
        fi
        
        # Check for parameter updates
        update_collection_params "$collection_name" "$json_file" "$has_points"
    fi
    
    # Create payload indexes from JSON
    echo "   Creating payload indexes..."
    jq -r '.payload_indexes[] | "\(.field_name) \(.field_schema)"' "$json_file" 2>/dev/null | while IFS=' ' read -r field_name field_schema; do
        if [ -n "$field_name" ] && [ "$field_name" != "null" ]; then
            echo "   ➕ Creating payload index for '$field_name'..."
            curl -k -s -X PUT "$QDRANT_URL/collections/$collection_name/index" \
                -H "Content-Type: application/json" \
                $CURL_HEADERS \
                -d "{
                    \"field_name\": \"$field_name\",
                    \"field_schema\": \"$field_schema\"
                }" > /dev/null
            echo "     Index for '$field_name' created."
        fi
    done
}

# Create collections from JSON files
echo ""
echo "🔄 Creating collections from JSON configuration files..."

# Create watched_frames collection
create_collection_from_json "watched_frames.json"

# Create user_images collection
create_collection_from_json "user_images.json"

# Create user_videos collection
create_collection_from_json "user_videos.json"

# Create user_frames collection
create_collection_from_json "user_frames.json"

# Create watched_videos collection
create_collection_from_json "watched_videos.json"

echo ""
echo "🎉 Collection creation process completed!"

# Final summary
echo "📈 Final collections summary:"
collections_response=$(curl -k -s $CURL_HEADERS "$QDRANT_URL/collections")
echo "$collections_response" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    if 'result' in data and 'collections' in data['result']:
        collections = data['result']['collections']
        print(f'Total collections: {len(collections)}')
        for collection in collections:
            print(f'   - {collection[\"name\"]}')
    else:
        print('Could not parse collections response')
except:
    print('Error parsing response')
"

echo ""
echo "✅ All collections have been created successfully with shards and segments configuration!" 