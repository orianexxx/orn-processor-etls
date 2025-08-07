# Video Cropper ETL Service

Automated video border cropping service for the Oriane platform with built-in monitoring, health checks, and Kubernetes-native deployment support.

## Overview

This service processes videos from various platforms, automatically detecting and removing black borders/letterboxing to optimize video content. It operates as a message-driven ETL service with job-based lifecycle management, consuming jobs from RabbitMQ and processing videos stored in S3.

### Key Features

- **Automatic Border Detection**: Uses FFmpeg's cropdetect filter with multi-probe sampling
- **Job-Based Processing**: Processes configurable number of messages then exits (pod lifecycle)
- **Health Monitoring**: Built-in health check server with Prometheus metrics
- **Error Recovery**: Automatic retry with exponential backoff and Dead Letter Queue (DLQ) support
- **Path Security**: Comprehensive validation to prevent path traversal attacks
- **Kubernetes Native**: Designed for deployment as Kubernetes Jobs with HPA support

## S3 Path Structure

### Input Path Format
```
oriane-contents/<platform>/<code>/video.mp4
```

### Output Path Format
```
oriane-crops/<platform>/<code>/video.mp4
```

### Components

- **platform**: Video source platform identifier
  - Valid values: `youtube`, `vimeo`, `instagram`, `tiktok`, `facebook`, `twitter`, `custom`
  - Case-insensitive (normalized to lowercase)
  
- **code**: Unique video/content identifier
  - Format: Alphanumeric characters, underscores, and hyphens only (`[a-zA-Z0-9_-]+`)
  - Maximum length: 100 characters
  - Examples: `dQw4w9WgXcQ`, `reel_123456`, `user-video-123`

### Path Validation & Security

The service implements comprehensive path validation to prevent security issues:

1. **Path Traversal Prevention**: Blocks any attempts to use `..`, `/`, or `\` in path components
2. **Platform Validation**: Only accepts predefined platform values
3. **Code Format Validation**: Enforces strict alphanumeric + underscore/hyphen pattern
4. **Component Sanitization**: Strips whitespace and validates non-empty values

### Examples

✅ **Valid Paths:**
- `youtube/dQw4w9WgXcQ/video.mp4`
- `instagram/reel_123456789/video.mp4`
- `tiktok/user-video-123/video.mp4`
- `custom/my_custom_video/video.mp4`

❌ **Invalid Paths (Rejected):**
- `../parent/code/video.mp4` (path traversal)
- `invalid_platform/code/video.mp4` (unknown platform)
- `youtube/invalid@code/video.mp4` (invalid characters)
- `youtube//video.mp4` (empty code)

## Message Format

### Input Message
```json
{
  "video_id": "unique-video-id",
  "job_id": "job-123",
  "input_s3_key": "youtube/dQw4w9WgXcQ/video.mp4",
  "platform": "youtube",  // Optional override
  "code": "dQw4w9WgXcQ"   // Optional override
}
```

### Platform/Code Resolution

1. If `platform` and `code` are provided in the message, they override the S3 path parsing
2. Otherwise, the service extracts platform and code from the `input_s3_key` path
3. All values are validated and sanitized before use

### Output Message
```json
{
  "video_id": "unique-video-id",
  "job_id": "job-123",
  "platform": "youtube",
  "code": "dQw4w9WgXcQ",
  "cropped_s3_key": "youtube/dQw4w9WgXcQ/video.mp4",
  "original_s3_key": "youtube/dQw4w9WgXcQ/video.mp4"
}
```

## Configuration

All configuration is managed through environment variables (`.env` file):

```bash
# S3 Configuration
S3_REGION=us-east-1

# RabbitMQ Configuration
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_USERNAME=guest
RABBITMQ_PASSWORD=guest
RABBITMQ_QUEUE=video-cropper

# Processing Configuration
BORDER_THRESHOLD=16
CONFIDENCE_THRESHOLD=0.95
MIN_BORDER_SIZE=10
MAX_BORDER_SIZE=500
```

## Architecture

### System Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│              │     │              │     │              │
│  RabbitMQ    │────▶│ Video Cropper│────▶│   S3 Crops   │
│   Queue      │     │   Service    │     │   Bucket     │
│              │     │              │     │              │
└──────────────┘     └──────────────┘     └──────────────┘
        │                    │                    │
        │                    ▼                    │
        │            ┌──────────────┐            │
        │            │              │            │
        │            │ S3 Contents  │            │
        │            │    Bucket    │            │
        │            │              │            │
        │            └──────────────┘            │
        │                    │                    │
        ▼                    ▼                    ▼
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│     DLQ      │     │Health Server │     │  Prometheus  │
│   (Errors)   │     │  :8080       │────▶│   Metrics    │
└──────────────┘     └──────────────┘     └──────────────┘
```

### Component Architecture

```python
# Core Components
├── main.py                 # Entry point with job lifecycle management
├── config.py              # Configuration management (AppConfig)
├── message_handler.py     # RabbitMQ message processing
├── job_processor.py       # Video processing orchestration
├── border_crop.py         # FFmpeg border detection/cropping
├── health_server.py       # Health checks and metrics
└── error_handler.py       # Error handling and retry logic

# Supporting Components
├── utils/
│   ├── rabbitmq_client.py  # RabbitMQ connection management
│   └── s3_client.py        # S3 operations wrapper
└── docker/
    └── Dockerfile          # Container image definition
```

### Message Flow Architecture

1. **Input Queue** → Service consumes messages with video processing requests
2. **Processing Pipeline**:
   - Path validation and sanitization
   - S3 download with retry logic
   - Multi-probe border detection
   - FFmpeg cropping with optimal encoding
   - S3 upload with validation
3. **Output Queue** → Publishes success messages for downstream processing
4. **DLQ Routing** → Failed messages routed to DLQ after max retries

## Processing Flow

1. **Message Reception**: Service receives message from RabbitMQ queue
2. **Path Validation**: Validates and extracts platform/code from S3 path
3. **Video Download**: Downloads video from `oriane-contents` bucket
4. **Border Detection**: Analyzes video to detect black borders
5. **Video Cropping**: Removes detected borders using FFmpeg
6. **Upload Result**: Uploads cropped video to `oriane-crops` bucket
7. **Message Forwarding**: Sends completion message to next queue (if configured)

## Testing

### Run validation tests:
```bash
python3 py/test_s3_validation.py
```

This tests:
- Path parsing and validation
- Platform/code validation
- Path traversal prevention
- Sanitization logic

## Running the Service

### Development
```bash
cd py
python3 -m main --log-level DEBUG
```

### Production (Docker)
```bash
docker-compose up
```

### Job-based Processing
```bash
# Process exactly 10 messages then exit
python3 -m main --message-limit 10
```

## Error Handling

- **Invalid Paths**: Rejected with detailed error message, sent to DLQ
- **Processing Failures**: Retried according to RabbitMQ configuration
- **Permanent Failures**: Sent to permanent DLQ after max retries

## Security Features

1. **Input Validation**: Strict validation of all input parameters
2. **Path Sanitization**: Prevention of path traversal attacks
3. **Platform Whitelisting**: Only predefined platforms accepted
4. **Code Format Enforcement**: Strict character set for video codes
5. **Component Length Limits**: Maximum length enforcement

## Contributors

Alex Colls
