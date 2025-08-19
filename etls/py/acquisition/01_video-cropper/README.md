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
- ⚡ **Performance Optimizations**: Connection pooling and optimized processing
- 🧪 **Comprehensive Testing**: Unit tests, integration tests, and E2E validation

## 📋 **Architecture**

| Component                   | Description                              | Location                              |
| --------------------------- | ---------------------------------------- | ------------------------------------- |
| 🚪 **Entry Point**          | Service launcher with CLI options        | `src/main.py`                         |
| 🎬 **Video Processor**      | Core cropping logic (reusable)           | `_shared/processors/video_cropper.py` |
| 🔄 **Service Orchestrator** | Message consumption & processing flow    | `src/service.py`                      |
| ⚙️ **Configuration**        | Environment-based config with validation | `config/config.py`                    |
| 🏥 **Health Server**        | HTTP health check endpoints              | `_shared/services/health_server.py`   |
| 🚨 **Error Handler**        | Smart error classification               | `_shared/handlers/error_handler.py`   |
| 📊 **Metrics System**       | Performance monitoring & tracking        | `_shared/metrics.py`                  |
| 🐳 **Docker Image**         | Production container with FFmpeg         | `Dockerfile`                          |

## 🌐 **Supported Platforms**

- 📸 **Instagram** (`instagram`)
- 🎵 **TikTok** (`tiktok`)
- 🐦 **X** (`x`)
- 👥 **LinkedIn** (`linkedin`)
- 📺 **YouTube** (`youtube`)
- 🎬 **Vimeo** (`vimeo`)
- 🏢 **Oriane** (`oriane`) - For E2E testing
- 🧪 **Test** (`test`) - For E2E testing

## 🎬 **Video Formats**

Currently supported:

- 📹 **MP4** (`.mp4`)

Not supported:

- 🎞️ **AVI** (`.avi`)
- 🎬 **MOV** (`.mov`)
- 📺 **MKV** (`.mkv`)
- 🌐 **WebM** (`.webm`)
- 📱 **M4V** (`.m4v`)

## 👀 **Overview**

The service automatically detects and crops single color borders and gradient
borders from videos, then uploads the processed results to S3 with the following paths by default:

📦 **Video Storage**

Input:

```
s3://oriane-contents/<platform>/<code>/video.mp4
```

Output:

```
s3://oriane-crops/<platform>/<code>/video.mp4
```

✉️ **Message Format**

Each message is an array of video identifiers:

```json
{
  "platform": "instagram",
  "code": "C_2tlNVJHjo"
}
```

🧬 **Processing Flow**

```
1. 🐰 Pull message: Pull message from RabbitMQ, if the queue is empty, ❌ Exit.
2. 🛡️ Message validation: if the message is not a correct dict (`{ platform: str<valid-platform>, code: str}`), send message to DLQ and ❌ Exit.
3. 🛡️ Video validation: if the video is not found or surpasses the size limit, send message to DLQ and ❌ Exit.
4. 📥 S3 Download: download the video from S3 input.
5. 🎬 FFmpeg Crop: detect borders and crop the video if needed.
6. 📤 S3 Upload: upload the processed video to S3 output.
    ✅ If SUCCEED: send message to DLX.
    🚨 If FAILED: send message to DLQ.
7. 🛡️ Runtime limiter:
8.🔄 Iterate each video identifier
```

## ⚡ **Quick Start**

### ⚙️ **Configuration**

Set enviroment varibles. Create `.env` from `.env.sample`:

```bash
cp config/.env.sample config/.env
```

☁️ **AWS**

Add AWS credentials:

```bash
ORN_AWS_ACCESS_KEY_ID=****
ORN_AWS_SECRET_ACCESS_KEY=****
```

It must have access to the following S3 buckets:

- `oriane-contents`
- `oriane-crops`

Change the following environment variables to point to different S3 buckets:

```bash
ORN_AWS_S3_INPUT_BUCKET=oriane-contents
ORN_AWS_S3_OUTPUT_BUCKET=oriane-crops
```

🐰 **RABBITMQ**

Use `<repo-root>/rabbitmq/start.sh` to start RabbitMQ with the `<repo-root>/rabbitmq/config.json` configuration.

```bash
ORN_RABBITMQ_HOST=localhost
ORN_RABBITMQ_VHOST=/
ORN_RABBITMQ_PROTOCOL=amqp
ORN_RABBITMQ_PORT=5672
ORN_RABBITMQ_USERNAME=****
ORN_RABBITMQ_PASSWORD=****
ORN_RABBITMQ_QUEUE_NAME=video-cropper.q
ORN_RABBITMQ_DLQ_EXCHANGE_NAME=video-cropper.dlx
ORN_RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY=video-cropper
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME=video-to-frames.qx
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY=video-to-frames
```

⚡ **FFMPEG**

By default GPU acceleration is activated (NVIDIA CUDA):

```bash
ORN_CROP_HWACCEL=cuda
```

If fails `cuda` it will try `opencl` (cross-vendor compute language (Intel, AMD, NVIDIA, etc.)).

```bash
ORN_CROP_HWACCEL=opencl
```

If fails, GPU hardware is not available, the it still jumps to CPU:

```bash
ORN_CROP_HWACCEL=
```

Just leave it empty for CPU processing.

ℹ️ **Info**

You can set the logging level `ORN_LOG_LEVEL` with the following labels:

```
- DEBUG
- INFO (default)
- WARNING
- ERROR
- CRITICAL
```

Leave empty to deactivate logging:

```bash
ORN_LOG_LEVEL=
```

### 🧪 **Run E2E Test**

After configuring the environment variables (`./config/.env`), you can use `test_image.sh` to run the E2E test. It will:

1. 🔨 Build the Docker image from `./src/`
2. 🐰 Start RabbitMQ (Optional)
3. 📤 Publish `./test/test_messages.json` to the queue
4. 🎬 Run the `video-cropper-py` image
5. ✅ Verify outputs in S3 (Optional)
6. 🐰 Stop RabbitMQ (Optional)

#### 📦 **Commands**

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
- ⚠️ **Critical Errors**: System failures → Alert (TODO) & retry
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
  "video_id": "instagram:C_8dpZPSVRJ",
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
