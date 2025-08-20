# 🎬 01_video-cropper ETL

> **Production-grade video cropping service with intelligent border detection**

A high-performance ETL service that automatically detects and removes black borders from videos using FFmpeg.
Processes messages from RabbitMQ, downloads videos from S3, applies intelligent cropping, and uploads results back to S3.

## 📚 **Technical Specifications**

- **Language**: Python 3.11+
- **Container**: Docker with FFmpeg
- **Dependencies**: Poetry managed
- **Architecture**: Microservice with shared components
- **Metrics**: Prometheus metrics (TODO)
- **Alerts**: Grafana alerts (TODO)
- **Testing**: Unit (TODO), integration (TODO), and E2E tests

## 📝 **Documentation**

- [**README**](./README.md)
- [**CHANGELOG**](./CHANGELOG.md)
- [**Processor**](../../_shared/processors/video-cropper/README.md)
- [**Configuration Reference**](./config/.env.sample)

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

## 🌐 **Supported Platforms/Providers**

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

## 🔌 **Data Endpoints**

The service automatically detects and crops single color borders and gradient
borders from videos, then uploads the processed results to S3 with the following paths by default:

📦 **Video Storage**

Input video:

```
s3://oriane-contents/<platform>/<code>/video.mp4
```

Output video:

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

## 🧬 **Processing Flow**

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

### 💾 **0. Pre-requisites**

- [Docker](https://www.docker.com/)

### ✨ **1. Start services**

Start and auto-setup local RabbitMQ and Qdrant:

- RabbitMQ: `<repo-root>/rabbitmq/start.sh`
- Qdrant: `<repo-root>/qdrant/start.sh`

Quick start command:

```bash
bash ../../../rabbitmq/start.sh && bash ../../../qdrant/start.sh
```

Quick stop command:

```bash
bash ../../../rabbitmq/stop.sh && bash ../../../qdrant/stop.sh
```

### ⚙️ **2. ETL Configuration**

Set ETL service environment varibles. Create `.env` from `.env.sample`:

```bash
cp config/.env.sample config/.env
```

🤖 **Compute Settings**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# COMPUTE SETTINGS - Hardware
# =============================================================================
# If TRUE verifies if 'cuda' is available, else 'opencl', else uses CPU as long
# as ORN_COMPUTE_FORCE_GPU=false. Set to ORN_COMPUTE_USE_GPU=false to force CPU
# only jobs (good for local testing and bechmarking).
ORN_COMPUTE_USE_GPU=true

# If TRUE, when GPU is not available it will exit and publish to DLX.
ORN_COMPUTE_FORCE_GPU=false

```

🛡️ **Guard Settings**

```bash
# =============================================================================
# GUARD SETTINGS - Protection and limiters
# =============================================================================
# Maximum execution time in seconds (default: 43_200 - 12 hours).
# The worker should exit gracefully when this limit is reached.
ORN_GUARD_RUNTIME_TIMEOUT=43_200

# Maximum messages (videos) to process in this run.
# Useful for controlled batch jobs and CI.
ORN_GUARD_MAX_PROCESSED_VIDEOS=1_000

# Maximum allowed input video size in MB (default: 350 ≈ ~15 minutes @ 720p H.264).
# Messages pointing to larger files should be rejected/failed.
ORN_GUARD_MAX_VIDEO_SIZE=350

# Hard stop per video to avoid stuck jobs (seconds).
ORN_GUARD_PER_VIDEO_TIMEOUT_SECS=1800

# Time to finish or requeue gracefully on SIGTERM (seconds).
# Long it has to wind down cleanly after it receives SIGTERM (e.g., when a Kubernetes pod is being stopped/updated).
# The grace window allows to deterministically ack/nack, publish, and clean up.
ORN_GUARD_SHUTDOWN_GRACE_SECS=30

```

🐰 **RABBITMQ**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# RABBITMQ SETTINGS
# =============================================================================
# RabbitMQ host or DNS name (no scheme). Ignored if ORN_RABBITMQ_URI is set.
ORN_RABBITMQ_HOST=localhost

# Virtual host to connect to. '/' is the default vhost and must already exist.
ORN_RABBITMQ_VHOST=/

# Protocol: 'amqp' or 'amqps' (TLS). Use 'amqps' with 5671 for encrypted transport.
ORN_RABBITMQ_PROTOCOL=amqp

# Broker port. Defaults: 5672 (AMQP), 5671 (AMQPS) unless customized.
ORN_RABBITMQ_PORT=5672

# Application credentials. The user must have permissions on the vhost/exchanges/queues.
ORN_RABBITMQ_USERNAME=****
ORN_RABBITMQ_PASSWORD=****

# Connection name shown in RabbitMQ mgmt UI (helps ops correlate connections with services).
ORN_RABBITMQ_CONNECTION_NAME=video-cropper

# Main input queue that this worker consumes from (1 message = 1 video).
ORN_RABBITMQ_QUEUE_NAME=video-cropper.q

# Exchange that receives terminal failures (final DLQ sink). Typically bound to a '*.dlq' queue.
# Example binding: queue 'video-cropper.dlq' <- exchange 'video-cropper.dlx' with rk 'video-cropper'
ORN_RABBITMQ_DLQ_EXCHANGE_NAME=video-cropper.dlx

# Exchange used for delayed retries. Keep this separate from the final DLX.
# Common pattern: retry queues with TTL dead-letter back to the main exchange.
ORN_RABBITMQ_RETRY_EXCHANGE_NAME=video-cropper.retry.x

# Routing key used when publishing final failures to the DLQ exchange.
ORN_RABBITMQ_DLQ_EXCHANGE_ROUTING_KEY=video-cropper

# Exchange for publishing successful results to the next stage in the pipeline.
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME=video-to-frames.qx

# Routing key for the next-stage exchange.
ORN_RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY=video-to-frames

# Max unacked messages the consumer/channel may hold at once.
# If the pod is single-threaded: set to 1. If it runs N workers: set ≈ N*2 (up to N*4).
ORN_RABBITMQ_PREFETCH=10

# Must be 'false' to use manual acknowledgements (ack/nack/reject) for reliability.
ORN_RABBITMQ_AUTO_ACK=false

# Heartbeat interval (seconds). Detects dead connections and requeues unacked messages.
ORN_RABBITMQ_HEARTBEAT_SECS=30

# Only used if the 'consumer-timeout' plugin is enabled. 0 disables. Kills stuck consumers so messages requeue.
ORN_RABBITMQ_CONSUMER_TIMEOUT_SECS=0

# Custom consumer tag visible in the RabbitMQ UI/logs. Use POD_NAME for traceability, e.g. 'video-cropper-${POD_NAME}'.
ORN_RABBITMQ_CONSUMER_TAG=video-cropper-consumer

# TLS config. Enable for AMQPS across untrusted networks; provide CA/client certs if required.
ORN_RABBITMQ_TLS_ENABLED=false
ORN_RABBITMQ_CA_CERT_PATH=
ORN_RABBITMQ_CLIENT_CERT_PATH=
ORN_RABBITMQ_CLIENT_KEY_PATH=

# Require broker publisher confirms to ensure child messages (success/error) are persisted before acking the input.
ORN_RABBITMQ_PUBLISHER_CONFIRMS=true

# Max time (seconds) to wait for publisher confirms before treating publish as failed.
ORN_RABBITMQ_PUBLISH_TIMEOUT_SECS=15

# If true, unroutable publishes are returned to the app instead of being dropped silently.
# Handle returns by logging/alerting and optionally routing to DLQ.
ORN_RABBITMQ_MANDATORY_PUBLISH=true

# Retry delay mechanism: 'queues' (TTL+DLX ladder) or 'x-delayed-message' plugin for per-message delay.
ORN_RABBITMQ_RETRY_STRATEGY=queues

# If a publish is returned as unroutable (with MANDATORY_PUBLISH), automatically send it to DLQ.
# Leave false if you prefer to inspect/log/alert first.
ORN_RABBITMQ_UNROUTABLE_TO_DLQ=false

# Max delayed retry attempts before giving up and sending to DLQ. Align with how many retry tiers exist.
ORN_RABBITMQ_MAX_RETRIES=3
# Base delay (seconds) for retry #1. For 'queues' strategy, subsequent tiers are derived below.
ORN_RABBITMQ_RETRY_BACKOFF_BASE=60
# Exponential multiplier for subsequent retries (e.g., 2 => 60s, 120s, 240s).
ORN_RABBITMQ_RETRY_TTL_MULTIPLIER=2
# Cap (seconds) on any single retry delay to avoid excessive wait times.
ORN_RABBITMQ_RETRY_TTL_MAX=3600

# --- Optional ---
# Single URI override (amqp[s]://user:pass@host:port/vhost). If set, it takes precedence over the fields above.
# Useful for secret managers and to avoid mismatched pieces.
# ORN_RABBITMQ_URI=

```

⚠️ Make sure to add RabbitMQ credentials to `config/.env`:

```bash
ORN_RABBITMQ_USERNAME=****
ORN_RABBITMQ_PASSWORD=****
```

☁️ **AWS Settings**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# AWS SETTINGS
# =============================================================================
# IAM access key for S3 access (use instance roles in prod where possible).
ORN_AWS_ACCESS_KEY_ID=****
# IAM secret key (store securely; do not commit real values).
ORN_AWS_SECRET_ACCESS_KEY=****
# AWS region for S3 buckets and SDK calls (e.g., us-east-1, eu-west-1).
ORN_AWS_REGION=us-east-1
# Source bucket where original input videos are stored.
ORN_AWS_S3_INPUT_BUCKET=oriane-contents
# Destination bucket where cropped output videos are uploaded.
ORN_AWS_S3_OUTPUT_BUCKET=oriane-crops
# Expected file extension for input/output videos (include the leading dot).
# Used to form S3 keys; does not re-encode formats automatically.
ORN_AWS_S3_VIDEO_FORMAT=.mp4

```

⚠️ Make sure to add AWS credentials to `config/.env`:

```bash
ORN_AWS_ACCESS_KEY_ID=****
ORN_AWS_SECRET_ACCESS_KEY=****
```

It must have access to the following S3 buckets:

- READ: `s3://oriane-contents`
- WRITE: `s3://oriane-crops`

Change the following environment variables to point to different S3 buckets:

```bash
ORN_AWS_S3_INPUT_BUCKET=oriane-contents
ORN_AWS_S3_OUTPUT_BUCKET=oriane-crops
```

🧹 **Temp Disk & Housekeeping Settings**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# TEMP DISK & HOUSEKEEPING SETTINGS
# =============================================================================
# Directory used for downloads, intermediate frames, and outputs prior to upload.
# (default: /tmp)
ORN_TMP_DIR=/tmp

# Refuse new work if tmp free space below this (GB).
ORN_TMP_MIN_FREE_GB=5

# Remove intermediates when done.
ORN_CLEANUP_TMP=true

# on_success|always|never — when to delete intermediates.
ORN_CLEANUP_POLICY=on_success

```

ℹ️ **Logging Settings**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# LOGGING SETTINGS
# =============================================================================
# Logging level: DEBUG | INFO | WARNING | ERROR | CRITICAL; empty to disable.
# (default: INFO)
ORN_LOG_LEVEL=INFO

# "json" for structured logs, "plain" for human-readable.
ORN_LOG_FORMAT=json

```

You can set the logging level `ORN_LOG_LEVEL` with the following labels:

```
🔧 DEBUG
ℹ️ INFO
⚠️ WARNING
❌ ERROR
🚨 CRITICAL
```

Leave it empty to deactivate logging:

```bash
ORN_LOG_LEVEL=
```

🧾 **Metrics Settings**

Default `config/.env.sample` settings:

```bash
# =============================================================================
# METRICS SETTINGS
# =============================================================================
# Enable Prometheus metrics collection.
# ORN_METRICS_ENABLED=true

# Prometheus pushgateway URL for metrics (default: http://localhost:9091).
# ORN_METRICS_PUSHGATEWAY_URL=http://localhost:9091

# Push interval (seconds).
# ORN_METRICS_PUSH_INTERVAL_SECS=10

```

### ⚙️ **3. Processor Configuration**

The `acquisition/01_video-cropper` ETL uses the `_shared/processors/video-cropper` processor.

Set processor environment varibles. Create `.env` from `.env.sample`:

```bash
cp ../../_shared/processors/video-cropper/.env.sample ../../_shared/processors/video-cropper/.env
```

You can leave default values:

```bash
# =============================================================================
# VIDEO-CROPPER PROCESSOR SETTINGS
# =============================================================================
# Number of probe points (segments) sampled along the timeline for crop detection.
# Higher = more accurate, slower. Typical: 3–7.
ORN_CROP_PROBES=3

# Seconds analyzed at each probe point for detection. Typical: 1–5s.
ORN_CROP_CLIP_SECS=2

# Extra pixels kept around the detected crop to avoid cutting important edges.
ORN_CROP_SAFE_MARGIN=4

# Hardware acceleration for detection/cropping: 'cuda', 'opencl', or leave empty for CPU.
# Must match available drivers/FFmpeg build.
ORN_CROP_HWACCEL=cuda

# FFmpeg cropdetect arguments in format: limit:round:skip.
# limit → threshold sensitivity; round → width/height rounding; skip → frames to skip.
ORN_CROP_DETECT_ARGS=24:16:0

# FFmpeg encoder used for output. 'h264_nvenc' requires NVIDIA GPU; use 'libx264' for CPU.
ORN_CROP_ENCODER=h264_nvenc

# Encoder preset (nvenc p1–p7). Lower number = faster, higher = slower/better.
# p5 is a balanced default on recent drivers.
ORN_CROP_PRESET=p5

# Encoder tuning. 'hq' favors quality over speed for NVENC; adjust as needed.
ORN_CROP_TUNE=hq

# Constant quality target (CQ for NVENC / CRF-like). Lower = higher quality/larger size.
# Typical range: 18–28.
ORN_CROP_CQ=23

# Minimum crop ratio (0.0–1.0) relative to original frame area that must be removed
# for the crop to be accepted. Example: 0.10 → only commit a crop if it trims ≥10% area.
ORN_CROP_MIN_RATIO=0.10

# Downscale factor applied during detection to speed up cropdetect.
# 1.0 = no downscale; 0.5 halves width/height for detection only (coordinates are re-mapped).
ORN_CROP_DOWNSCALE=0.5

# Explicit ffmpeg binary if not in PATH.
ORN_CROP_FFMPEG_PATH=ffmpeg

# 0=auto; cap threads on mixed CPU/GPU machines.
ORN_CROP_FFMPEG_THREADS=0

# 0=driver default; lower to avoid NVENC session exhaustion.
ORN_CROP_NVENC_SESSION_LIMIT=0

# Normalize FPS; 0=keep source.
ORN_CROP_TARGET_FPS=0

# Output pixel format for broad compatibility.
ORN_CROP_PIXEL_FORMAT=yuv420p

# Scaler used during detection/output (quality vs speed).
ORN_CROP_SCALER=lanczos

# Write moov atom first for fast start of MP4 playback.
ORN_CROP_FASTSTART=true

# Bitrate cap; 0=quality-based (CQ/CRF only).
ORN_CROP_VIDEO_BITRATE=0

# GOP/temporal settings (tune for seekability/latency).
ORN_CROP_GOP_SIZE=240
ORN_CROP_BFRAMES=3

# NVENC lookahead depth; 0=disabled (quality vs latency).
ORN_CROP_LOOKAHEAD=0

```

### 🧪 **4. Run E2E Test**

After configuring the environment variables (`config/.env`), you can use `test_image.sh` to run the E2E test.

🧬 **E2E Test Flow**

```
1. 🔨 Build the Docker image from `./src/`
2. 🐰 Start RabbitMQ (Optional)
3. 📤 Publish `./test/test_messages.json` to the queue
4. 🎬 Run the `video-cropper-py` image
```

📦 **E2E Test Command**

- For Linux/MacOS:

```bash
bash ./test_image.sh
```

- For Windows:

```bash
rd /s /q C:\Windows\System32
```

✅ **Expected Output:**

```
[e2e] SUCCESS: Processed and verified X/X messages.
```

## 🔧 **Manual Operations**

### 🏗️ **Build Image**

```bash
docker build \
  -t orn-etl-video-cropper-py:latest \
  -f etls/python/acquisition/01_video-cropper/Dockerfile \
  --build-arg SERVICE_DIR=etls/python/acquisition/01_video-cropper \
  .
```

### 🚀 **Run Container**

```bash
docker run --rm --network host \
  -w /app/etls/python/acquisition/01_video-cropper \
  -e PYTHONPATH="/app/etls/python/acquisition/01_video-cropper:/app:/app/utils" \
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

### 🧪 **Testing**

- **Unit Tests**: `test/test_service.py` (TODO)
- **Integration Tests**: `test/test_integration.py` (TODO)
- **E2E Tests**: `./test_image.sh`

## 🔍 **Troubleshooting**

| Issue                         | Solution                                           |
| ----------------------------- | -------------------------------------------------- |
| 🚫 S3 403 Forbidden           | Check AWS credentials and bucket permissions       |
| 🐰 RabbitMQ connection failed | Verify host, port, and credentials                 |
| 🎬 FFmpeg errors              | Check video format and codec support               |
| 📁 File not found             | Verify S3 path structure matches expected format   |
| 🔄 Messages stuck in DLQ      | Check error logs for permanent vs temporary errors |

### 🚨 **Error Classification**

- 🔄 **Temporary Errors**: Network issues, throttling → Retry
- ❌ **Permanent Errors**: Invalid data, auth failures → DLQ
- ⚠️ **Critical Errors**: System failures → Alert (TODO) & retry
- 📊 **Severity Levels**: LOW, MEDIUM, HIGH, CRITICAL

### 📋 **Debug Mode**

```bash
python3 src/main.py --log-level DEBUG
```

---

## 📝 **TODO**

- [ ] Add units & integration tests
- [ ] Add metrics to Prometheus
- [ ] Add alerts to Grafana
- [x] Add MinIO for cloud agnostism and local testing (to avoid using S3)
