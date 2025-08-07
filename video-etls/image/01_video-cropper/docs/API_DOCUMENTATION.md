# API Documentation

## Message Queue API

The Video Cropper Service communicates via RabbitMQ message queues using JSON-formatted messages.

### Queue Configuration

| Queue Name | Type | Purpose |
|------------|------|---------|
| `video-cropper` | Input | Receives video processing requests |
| `video-cropper-output` | Output | Sends processing completion notifications |
| `video-cropper-dlq` | DLQ | Dead Letter Queue for failed messages |
| `video-cropper-retry` | Retry | Temporary queue for retry attempts |

### Message Formats

#### Input Message Schema

```json
{
  "video_id": "string",         // Required: Unique identifier for the video
  "job_id": "string",          // Required: Job tracking identifier
  "input_s3_key": "string",    // Required: S3 path to input video
  "platform": "string",        // Optional: Platform override
  "code": "string",           // Optional: Video code override
  "metadata": {               // Optional: Additional metadata
    "source": "string",
    "timestamp": "string",
    "user_id": "string"
  },
  "processing_options": {     // Optional: Processing overrides
    "crop_threshold": "number",
    "confidence_level": "number",
    "safe_margin": "number"
  }
}
```

##### Field Descriptions

- **video_id** (required): Unique identifier for the video being processed. Used for tracking and correlation.
  - Format: Any string up to 256 characters
  - Example: `"vid_20240101_abc123"`

- **job_id** (required): Identifier for the processing job. Used for batch tracking and monitoring.
  - Format: Any string up to 256 characters
  - Example: `"job_batch_001_2024"`

- **input_s3_key** (required): S3 object key for the input video file.
  - Format: `platform/code/filename`
  - Example: `"youtube/dQw4w9WgXcQ/video.mp4"`

- **platform** (optional): Override platform detection from S3 path.
  - Valid values: `youtube`, `vimeo`, `instagram`, `tiktok`, `facebook`, `twitter`, `custom`
  - Example: `"youtube"`

- **code** (optional): Override video code detection from S3 path.
  - Format: Alphanumeric, underscore, hyphen only (`[a-zA-Z0-9_-]+`)
  - Max length: 100 characters
  - Example: `"dQw4w9WgXcQ"`

- **metadata** (optional): Additional metadata for tracking and analytics.
  - **source**: Origin of the video request
  - **timestamp**: ISO 8601 timestamp of request creation
  - **user_id**: User who initiated the processing

- **processing_options** (optional): Override default processing parameters.
  - **crop_threshold**: FFmpeg cropdetect threshold (default: 24)
  - **confidence_level**: Minimum confidence for crop detection (0-1, default: 0.95)
  - **safe_margin**: Pixels to add as safety margin (default: 4)

##### Input Message Examples

**Minimal valid message:**
```json
{
  "video_id": "vid_001",
  "job_id": "job_001",
  "input_s3_key": "youtube/abc123/video.mp4"
}
```

**Full message with all fields:**
```json
{
  "video_id": "vid_20240101_001",
  "job_id": "batch_2024_001",
  "input_s3_key": "custom/user_upload_123/video.mp4",
  "platform": "custom",
  "code": "user_upload_123",
  "metadata": {
    "source": "web_upload",
    "timestamp": "2024-01-01T12:00:00Z",
    "user_id": "user_456"
  },
  "processing_options": {
    "crop_threshold": 16,
    "confidence_level": 0.98,
    "safe_margin": 8
  }
}
```

#### Output Message Schema

```json
{
  "video_id": "string",           // Original video identifier
  "job_id": "string",            // Original job identifier
  "platform": "string",          // Detected/provided platform
  "code": "string",             // Detected/provided video code
  "status": "string",           // Processing status
  "cropped_s3_key": "string",   // S3 path to cropped video
  "original_s3_key": "string",  // Original S3 path
  "processing_stats": {         // Processing statistics
    "duration_seconds": "number",
    "original_size_bytes": "number",
    "cropped_size_bytes": "number",
    "crop_dimensions": {
      "top": "number",
      "bottom": "number",
      "left": "number",
      "right": "number"
    },
    "confidence_score": "number"
  },
  "metadata": {},              // Original metadata passed through
  "timestamp": "string",       // Completion timestamp
  "service_version": "string"  // Service version that processed
}
```

##### Output Field Descriptions

- **status**: Processing result status
  - `success`: Video successfully cropped
  - `no_crop_needed`: No borders detected
  - `failed`: Processing failed (see error_message)

- **cropped_s3_key**: S3 location of the cropped video
  - Format: `platform/code/video.mp4`
  - Only present when status is `success`

- **processing_stats**: Detailed processing metrics
  - **duration_seconds**: Total processing time
  - **original_size_bytes**: Input file size
  - **cropped_size_bytes**: Output file size
  - **crop_dimensions**: Pixels cropped from each edge
  - **confidence_score**: Detection confidence (0-1)

##### Output Message Examples

**Successful processing:**
```json
{
  "video_id": "vid_001",
  "job_id": "job_001",
  "platform": "youtube",
  "code": "abc123",
  "status": "success",
  "cropped_s3_key": "youtube/abc123/video.mp4",
  "original_s3_key": "youtube/abc123/video.mp4",
  "processing_stats": {
    "duration_seconds": 45.2,
    "original_size_bytes": 104857600,
    "cropped_size_bytes": 98566144,
    "crop_dimensions": {
      "top": 140,
      "bottom": 140,
      "left": 0,
      "right": 0
    },
    "confidence_score": 0.98
  },
  "timestamp": "2024-01-01T12:01:45Z",
  "service_version": "1.0.0"
}
```

**No cropping needed:**
```json
{
  "video_id": "vid_002",
  "job_id": "job_002",
  "platform": "instagram",
  "code": "reel_456",
  "status": "no_crop_needed",
  "original_s3_key": "instagram/reel_456/video.mp4",
  "processing_stats": {
    "duration_seconds": 12.5,
    "confidence_score": 0.95
  },
  "timestamp": "2024-01-01T12:02:30Z",
  "service_version": "1.0.0"
}
```

#### Error Message Schema

When a message fails processing and is sent to the DLQ:

```json
{
  "original_message": {},      // Original input message
  "error": {
    "type": "string",         // Error classification
    "message": "string",      // Human-readable error message
    "details": "string",      // Technical details/stack trace
    "retry_count": "number",  // Number of retry attempts
    "timestamp": "string"     // Error occurrence timestamp
  },
  "service_info": {
    "version": "string",
    "instance_id": "string",
    "pod_name": "string"
  }
}
```

##### Error Types

| Error Type | Description | Retryable |
|------------|-------------|-----------|
| `validation_error` | Invalid message format or parameters | No |
| `s3_access_error` | Cannot access S3 bucket or object | Yes |
| `processing_error` | FFmpeg or border detection failure | Yes |
| `timeout_error` | Processing exceeded time limit | Yes |
| `resource_error` | Out of memory or disk space | Yes |
| `unknown_error` | Unexpected error | Yes |

## HTTP Health Check API

The service exposes HTTP endpoints on port 8080 for health monitoring.

### GET /health

Liveness probe endpoint.

**Response:**
```json
{
  "status": "healthy",
  "timestamp": "2024-01-01T12:00:00Z"
}
```

**Status Codes:**
- `200 OK`: Service is healthy
- `503 Service Unavailable`: Service is unhealthy

### GET /ready

Readiness probe endpoint.

**Response:**
```json
{
  "status": "ready",
  "timestamp": "2024-01-01T12:00:00Z"
}
```

**Status Codes:**
- `200 OK`: Service is ready to process messages
- `503 Service Unavailable`: Service is not ready

### GET /status

Detailed service status endpoint.

**Response:**
```json
{
  "state": "processing",
  "ready": true,
  "healthy": true,
  "processed_videos": 1234,
  "failed_videos": 5,
  "current_video": "youtube/abc123/video.mp4",
  "average_processing_time": 45.2,
  "uptime_seconds": 3600,
  "last_processed_time": "2024-01-01T11:59:00Z",
  "error_message": null,
  "configuration": {
    "queue": "video-cropper",
    "dlq_enabled": true,
    "max_retries": 3,
    "job_message_limit": 100
  }
}
```

### GET /metrics

Prometheus metrics endpoint.

**Response:** Prometheus text format metrics (see MONITORING.md for details)

## Message Flow Patterns

### Standard Processing Flow

```mermaid
sequenceDiagram
    participant Producer
    participant InputQueue as video-cropper
    participant Service as Video Cropper
    participant S3
    participant OutputQueue as video-cropper-output
    
    Producer->>InputQueue: Send message
    InputQueue->>Service: Consume message
    Service->>S3: Download video
    Service->>Service: Detect borders
    Service->>Service: Crop video
    Service->>S3: Upload result
    Service->>OutputQueue: Send completion
    Service->>InputQueue: ACK message
```

### Error Handling Flow

```mermaid
sequenceDiagram
    participant InputQueue as video-cropper
    participant Service as Video Cropper
    participant RetryQueue as video-cropper-retry
    participant DLQ as video-cropper-dlq
    
    InputQueue->>Service: Consume message
    Service->>Service: Processing fails
    
    alt Retryable error
        Service->>RetryQueue: Send with retry count
        RetryQueue->>InputQueue: Delayed requeue
    else Max retries exceeded
        Service->>DLQ: Send to DLQ
    else Non-retryable error
        Service->>DLQ: Send to DLQ immediately
    end
```

## Client Integration Examples

### Python Producer Example

```python
import json
import pika
from datetime import datetime

# Connect to RabbitMQ
connection = pika.BlockingConnection(
    pika.ConnectionParameters('localhost', 5672, '/',
    pika.PlainCredentials('guest', 'guest'))
)
channel = connection.channel()

# Declare queue
channel.queue_declare(queue='video-cropper', durable=True)

# Prepare message
message = {
    "video_id": f"vid_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
    "job_id": "job_batch_001",
    "input_s3_key": "youtube/dQw4w9WgXcQ/video.mp4",
    "metadata": {
        "source": "api",
        "timestamp": datetime.now().isoformat()
    }
}

# Send message
channel.basic_publish(
    exchange='',
    routing_key='video-cropper',
    body=json.dumps(message),
    properties=pika.BasicProperties(
        delivery_mode=2,  # Make message persistent
        content_type='application/json'
    )
)

print(f"Sent message: {message['video_id']}")
connection.close()
```

### Python Consumer Example

```python
import json
import pika

def process_completion(ch, method, properties, body):
    """Process completion messages from video-cropper-output queue."""
    message = json.loads(body)
    
    print(f"Video processed: {message['video_id']}")
    print(f"Status: {message['status']}")
    
    if message['status'] == 'success':
        print(f"Cropped video at: {message['cropped_s3_key']}")
        stats = message['processing_stats']
        print(f"Processing time: {stats['duration_seconds']}s")
        print(f"Crop dimensions: {stats['crop_dimensions']}")
    
    # Acknowledge message
    ch.basic_ack(delivery_tag=method.delivery_tag)

# Connect and consume
connection = pika.BlockingConnection(
    pika.ConnectionParameters('localhost')
)
channel = connection.channel()
channel.queue_declare(queue='video-cropper-output', durable=True)

channel.basic_consume(
    queue='video-cropper-output',
    on_message_callback=process_completion
)

print('Waiting for completion messages...')
channel.start_consuming()
```

### Node.js Example

```javascript
const amqp = require('amqplib');

async function sendVideoForProcessing(videoData) {
    const connection = await amqp.connect('amqp://localhost');
    const channel = await connection.createChannel();
    
    await channel.assertQueue('video-cropper', { durable: true });
    
    const message = {
        video_id: videoData.id,
        job_id: videoData.jobId,
        input_s3_key: videoData.s3Key,
        metadata: {
            source: 'nodejs_client',
            timestamp: new Date().toISOString()
        }
    };
    
    channel.sendToQueue(
        'video-cropper',
        Buffer.from(JSON.stringify(message)),
        { persistent: true }
    );
    
    console.log('Sent:', message);
    
    await channel.close();
    await connection.close();
}
```

## Rate Limiting and Throttling

### Message Processing Limits

- **Max concurrent processing**: Controlled by Kubernetes replica count
- **Per-pod message limit**: Set via `JOB_MESSAGE_LIMIT` environment variable
- **Processing timeout**: 5 minutes per video (configurable)

### Recommended Queue Settings

```yaml
# RabbitMQ queue arguments
x-message-ttl: 86400000        # 24 hours
x-max-length: 10000            # Max queue depth
x-overflow: reject-publish      # Reject new messages when full
x-dead-letter-exchange: dlx    # DLQ exchange
x-dead-letter-routing-key: video-cropper-dlq
```

## Versioning

### API Version

Current API version: `1.0.0`

The service version is included in all output messages for compatibility tracking.

### Breaking Changes Policy

- Major version changes indicate breaking API changes
- Minor version changes add functionality in a backward-compatible manner
- Patch version changes are backward-compatible bug fixes

### Version Compatibility Matrix

| Service Version | Message Format Version | Compatible Clients |
|----------------|------------------------|-------------------|
| 1.0.x | 1.0 | 1.0.x |
| 1.1.x | 1.0, 1.1 | 1.0.x, 1.1.x |
| 2.0.x | 2.0 | 2.0.x |

## Security Considerations

### Message Validation

All incoming messages are validated for:
- Required fields presence
- Data type correctness
- Path traversal prevention
- Platform whitelisting
- Code format enforcement

### S3 Access Control

- Service uses IAM roles or access keys with minimal required permissions
- Bucket policies restrict access to specific prefixes
- All S3 operations use HTTPS

### Queue Security

- Use TLS for RabbitMQ connections in production
- Implement proper authentication and authorization
- Rotate credentials regularly
- Monitor for unusual queue patterns

## Testing the API

### Unit Testing Message Handling

```python
import unittest
from message_handler import MessageHandler

class TestMessageHandler(unittest.TestCase):
    def test_valid_message(self):
        handler = MessageHandler()
        message = {
            "video_id": "test_001",
            "job_id": "job_001",
            "input_s3_key": "youtube/test/video.mp4"
        }
        result = handler.validate_message(message)
        self.assertTrue(result.is_valid)
    
    def test_invalid_platform(self):
        handler = MessageHandler()
        message = {
            "video_id": "test_002",
            "job_id": "job_002",
            "input_s3_key": "invalid_platform/test/video.mp4"
        }
        result = handler.validate_message(message)
        self.assertFalse(result.is_valid)
```

### Integration Testing

```bash
# Send test message
python3 -c "
import json
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
channel = connection.channel()

test_message = {
    'video_id': 'integration_test_001',
    'job_id': 'test_job_001',
    'input_s3_key': 'youtube/test_video/video.mp4'
}

channel.basic_publish(
    exchange='',
    routing_key='video-cropper',
    body=json.dumps(test_message)
)
print('Test message sent')
"

# Check processing status
curl http://localhost:8080/status

# Monitor output queue for completion
rabbitmqctl list_queues name messages_ready messages_unacknowledged
```

## Performance Considerations

### Message Size Limits

- Maximum message size: 128KB (RabbitMQ default)
- Large metadata should be stored in S3 and referenced by key
- Avoid embedding binary data in messages

### Throughput Optimization

1. **Batch Processing**: Group related videos in the same job_id
2. **Priority Queues**: Use message priority for urgent videos
3. **Parallel Processing**: Scale horizontally with multiple service instances
4. **Connection Pooling**: Reuse RabbitMQ connections

### Monitoring Key Metrics

- Message processing rate
- Queue depth and growth rate
- Processing duration percentiles
- Error rate by type
- DLQ accumulation rate

See MONITORING.md for detailed metrics and alerting setup.
