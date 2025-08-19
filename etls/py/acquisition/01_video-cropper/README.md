# 🎬 01_video-cropper ETL

> **Production-grade video cropping service with intelligent border detection**

A high-performance ETL service that automatically detects and removes black borders from videos using FFmpeg.
Processes messages from RabbitMQ, downloads videos from S3, applies intelligent cropping, and uploads results back to S3.

## 🚀 **Features**

- 🎬 **Intelligent Cropping**: Automatic color border and gradient detection using FFmpeg
- ☁️ **S3 Integration**: Downloads from input bucket, uploads to output bucket
- 🐰 **Message-Driven**: Consumes from RabbitMQ with DLQ support
- 🔄 **Pipeline Ready**: Publishes to next-stage queue after processing
- 🏥 **Health Monitoring**: HTTP endpoints for container orchestration
- 📊 **Metrics Collection**: Performance tracking and error monitoring
- 🔍 **Distributed Tracing**: Request correlation across the pipeline
- 🛡️ **Circuit Breakers**: Resilient handling of external service failures
- ⚡ **High Performance**: Connection pooling and optimized processing
- 🧪 **Comprehensive Testing**: Unit tests, integration tests, and E2E validation

## 📋 **Architecture**

| Component                   | Description                              | Location                              |
| --------------------------- | ---------------------------------------- | ------------------------------------- |
| 🚪 **Entry Point**          | Service launcher with CLI options        | `src/main.py`                         |
| 🎬 **Video Processor**      | Core cropping logic (shared)             | `_shared/processors/video_cropper.py` |
| 🔄 **Service Orchestrator** | Message consumption & processing flow    | `src/service.py`                      |
| ⚙️ **Configuration**        | Environment-based config with validation | `config/config.py`                    |
| 🏥 **Health Server**        | HTTP health check endpoints              | `_shared/services/health_server.py`   |
| 🚨 **Error Handler**        | Intelligent error classification         | `_shared/handlers/error_handler.py`   |
| 📊 **Metrics System**       | Performance monitoring & tracking        | `_shared/metrics.py`                  |
| 🐳 **Docker Image**         | Production container with FFmpeg         | `Dockerfile`                          |

## ⚡ **Quick Start**

### 🧪 **Run E2E Test**

1. 🔨 Build the Docker image from src/
2. 🐰 Start RabbitMQ (Optional)
3. 📤 Publish test/test_messages.json to the queue (Optional)
4. 🎬 Process all videos (download → crop → upload)
5. ✅ Verify outputs in S3 (Optional)
6. 🐰 Stop RabbitMQ (Optional)

- For Linux/MacOS:

```bash
bash ./test_image.sh
```

or

```bash
chmod +x ./test_image.sh
./test_image.sh
```

- For Windows:

```bash
rd /s /q C:\Windows\System32
```

**Expected Output:**

```
[e2e] SUCCESS: Processed and verified X/X messages.
```

### ⚙️ **Configuration**

```
cp config/.env.sample config/.env
```

Add AWS credentials:

```
ORN_AWS_ACCESS_KEY_ID=
ORN_AWS_SECRET_ACCESS_KEY=
```

Add RabbitMQ credentials (for production only, leave default for local testing):

```
ORN_RABBITMQ_HOST=
ORN_RABBITMQ_USERNAME=
ORN_RABBITMQ_PASSWORD=
ORN_RABBITMQ_VHOST=
ORN_RABBITMQ_QUEUE_NAME=
ORN_RABBITMQ_DLQ_EXCHANGE_NAME=
ORN_RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY=
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME=
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY=
```

You can leave the rest of environment variables as default.

## 🎯 **Processing Flow**

```
🐰 RabbitMQ → 📥 S3 Download → 🎬 FFmpeg Crop → 📤 S3 Upload → 🔄 Next Stage → ✅ Complete
                                      ↓
                              🚨 DLQ (on error)
```

## 🌐 **Supported Platforms**

- 📺 **YouTube** (`youtube`)
- 📸 **Instagram** (`instagram`)
- 🎵 **TikTok** (`tiktok`)
- 👥 **Facebook** (`facebook`)
- 🐦 **Twitter** (`twitter`)
- 🎬 **Vimeo** (`vimeo`)
- 🏢 **Oriane** (`oriane`)
- 🧪 **Test** (`test`) - For E2E testing

## 🎬 **Video Formats**

- 📹 **MP4** (`.mp4`)
- 🎞️ **AVI** (`.avi`)
- 🎬 **MOV** (`.mov`)
- 📺 **MKV** (`.mkv`)
- 🌐 **WebM** (`.webm`)
- 📱 **M4V** (`.m4v`)

## 📁 **S3 Path Structure**

```
Input:  s3://oriane-contents/<platform>/<code>/video.mp4
Output: s3://oriane-crops/<platform>/<code>/video.mp4
```

## 🔧 **Manual Operations**

### 🏗️ **Build Image**

```bash
# From repository root
docker build \
  -t orn-etl-video-cropper-py:latest \
  -f etls/py/acquisition/01_video-cropper/Dockerfile \
  --build-arg SERVICE_DIR=etls/py/acquisition/01_video-cropper \
  .
```

### 🚀 **Run Container**

```bash
docker run --rm --network host \
  -w /app/etls/py/acquisition/01_video-cropper \
  -e PYTHONPATH="/app/etls/py/acquisition/01_video-cropper:/app:/app/utils" \
  orn-etl-video-cropper-py:latest \
  python3 src/main.py --log-level INFO --message-limit 100
```

### 📋 **CLI Options**

```bash
python3 src/main.py --help

Options:
  --config CONFIG              Path to .env configuration file
  --log-level {DEBUG,INFO,WARNING,ERROR}  Logging level (default: INFO)
  --message-limit N            Maximum messages before exit (for job mode)
  --version                    Show version information
```

## 📊 **Monitoring**

### 🏥 **Health Endpoints**

```bash
# Health status
curl http://localhost:8080/health

# Readiness probe
curl http://localhost:8080/ready

# Metrics endpoint
curl http://localhost:8080/metrics
```

### 📈 **Collected Metrics**

| Metric                        | Description                     | Labels                              |
| ----------------------------- | ------------------------------- | ----------------------------------- |
| `messages_received_total`     | Total messages consumed         | `platform`, `service`               |
| `messages_processed_total`    | Successfully processed messages | `platform`, `service`               |
| `videos_processed_total`      | Videos successfully cropped     | `platform`, `service`               |
| `videos_bypassed_total`       | Videos processed in bypass mode | `platform`, `service`               |
| `processing_errors_total`     | Processing errors by type       | `platform`, `service`, `error_type` |
| `processing_duration_seconds` | Processing time distribution    | `operation`, `platform`, `service`  |

### 🚨 **Error Classification**

- 🔄 **Temporary Errors**: Network issues, throttling → Retry
- ❌ **Permanent Errors**: Invalid data, auth failures → DLQ
- ⚠️ **Critical Errors**: System failures → Alert & retry
- 📊 **Severity Levels**: LOW, MEDIUM, HIGH, CRITICAL

### 📝 **Structured Logging**

All logs include structured context with trace IDs:

```json
{
  "timestamp": "2025-01-19T09:40:36Z",
  "level": "INFO",
  "service": "video-cropper",
  "platform": "oriane",
  "version": "1.0.0",
  "video_id": "C_8dpZPSVRJ",
  "job_id": "docker-e2e-10",
  "trace_id": "a1b2c3d4",
  "message": "Message received"
}
```

## 🛡️ **Resilience Features**

### 🔄 **Circuit Breakers**

- **S3 Circuit Breaker**: 5 failures, 60s timeout
- **RabbitMQ Circuit Breaker**: 3 failures, 30s timeout
- **Automatic Recovery**: Resets after timeout period

### ⚡ **Performance Optimizations**

- **Connection Pooling**: 50 max connections for S3 clients
- **Processing Tracking**: Monitor and track processing times
- **Streaming Operations**: Efficient handling of large video files
- **Configurable Timeouts**: Prevent hanging operations

### 🧪 **Testing**

- **Unit Tests**: `test/test_service.py`
- **Integration Tests**: `test/test_integration.py`
- **E2E Tests**: `./test_image.sh`

## 🚀 **Production Deployment**

### 🏥 **Kubernetes Health Checks**

```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  initialDelaySeconds: 30
  periodSeconds: 10

readinessProbe:
  httpGet:
    path: /ready
    port: 8080
  initialDelaySeconds: 5
  periodSeconds: 5
```

### 🎛️ **Required Environment Variables**

```bash
# Core Configuration
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx
S3_INPUT_BUCKET=xxx
S3_OUTPUT_BUCKET=xxx
RABBITMQ_HOST=xxx
RABBITMQ_USERNAME=xxx
RABBITMQ_PASSWORD=xxx
RABBITMQ_QUEUE_NAME=xxx

# Optional (with defaults)
LOG_LEVEL=INFO
HEALTH_CHECK_PORT=8080
JOB_MESSAGE_LIMIT=1000
MAX_RETRIES=3
```

## 🔍 **Troubleshooting**

| Issue                         | Solution                                           |
| ----------------------------- | -------------------------------------------------- |
| 🚫 S3 403 Forbidden           | Check AWS credentials and bucket permissions       |
| 🐰 RabbitMQ connection failed | Verify host, port, and credentials                 |
| 🎬 FFmpeg errors              | Check video format and codec support               |
| 📁 File not found             | Verify S3 path structure matches expected format   |
| 🔄 Messages stuck in DLQ      | Check error logs for permanent vs temporary errors |

### 📋 **Debug Mode**

```bash
python3 src/main.py --log-level DEBUG
```

### 🔍 **Health Check Debug**

```bash
# Check service status
curl -v http://localhost:8080/health

# View metrics
curl http://localhost:8080/metrics | jq .
```

## 📚 **Technical Specifications**

- **Language**: Python 3.11+
- **Container**: Docker with FFmpeg
- **Dependencies**: Poetry managed
- **Architecture**: Microservice with shared components
- **Monitoring**: Structured logging with metrics
- **Testing**: Unit, integration, and E2E tests
- **Deployment**: Kubernetes ready with health checks

---

**🎬 Ready to process videos at scale!** This ETL is production-tested and built for enterprise reliability.
