# Performance Tuning Guide

This guide provides comprehensive performance tuning recommendations for the Video Cropper Service.

## Table of Contents

1. [Performance Baselines](#performance-baselines)
2. [FFmpeg Optimization](#ffmpeg-optimization)
3. [Queue Processing Optimization](#queue-processing-optimization)
4. [S3 Transfer Optimization](#s3-transfer-optimization)
5. [Memory Management](#memory-management)
6. [CPU Optimization](#cpu-optimization)
7. [Container Optimization](#container-optimization)
8. [Kubernetes Tuning](#kubernetes-tuning)
9. [Database and Cache Optimization](#database-and-cache-optimization)
10. [Monitoring and Profiling](#monitoring-and-profiling)

## Performance Baselines

### Expected Performance Metrics

| Video Size | Resolution | Expected Processing Time | Memory Usage | CPU Usage |
|------------|------------|-------------------------|--------------|-----------|
| < 100 MB | 720p | 10-30 seconds | 500 MB | 1 core |
| 100-500 MB | 1080p | 30-90 seconds | 1 GB | 2 cores |
| 500 MB - 1 GB | 1080p | 90-180 seconds | 2 GB | 2-3 cores |
| 1-2 GB | 4K | 180-360 seconds | 3 GB | 3-4 cores |

### Performance SLOs

- **P50 Latency**: < 60 seconds
- **P95 Latency**: < 180 seconds
- **P99 Latency**: < 300 seconds
- **Throughput**: > 10 videos/minute/instance
- **Success Rate**: > 99%

## FFmpeg Optimization

### Encoder Presets

```bash
# Performance vs Quality Trade-offs
# Fastest (lowest quality, highest speed)
export ORN_CROP_PRESET=ultrafast
export ORN_CROP_CQ=28

# Fast (balanced for speed)
export ORN_CROP_PRESET=faster
export ORN_CROP_CQ=25

# Medium (default, balanced)
export ORN_CROP_PRESET=medium
export ORN_CROP_CQ=23

# Slow (high quality, slower)
export ORN_CROP_PRESET=slow
export ORN_CROP_CQ=20

# Very Slow (highest quality, slowest)
export ORN_CROP_PRESET=veryslow
export ORN_CROP_CQ=18
```

### Hardware Acceleration

#### NVIDIA GPU (CUDA)

```bash
# Enable NVIDIA hardware acceleration
export ORN_CROP_HWACCEL=cuda
export ORN_CROP_ENCODER=h264_nvenc

# FFmpeg command with CUDA
ffmpeg -hwaccel cuda -hwaccel_output_format cuda \
  -i input.mp4 \
  -c:v h264_nvenc -preset fast -cq 23 \
  output.mp4
```

#### Intel Quick Sync (QSV)

```bash
# Enable Intel QSV
export ORN_CROP_HWACCEL=qsv
export ORN_CROP_ENCODER=h264_qsv

# FFmpeg command with QSV
ffmpeg -hwaccel qsv \
  -i input.mp4 \
  -c:v h264_qsv -preset faster \
  output.mp4
```

#### AMD (VAAPI)

```bash
# Enable VAAPI
export ORN_CROP_HWACCEL=vaapi
export ORN_CROP_ENCODER=h264_vaapi

# FFmpeg command with VAAPI
ffmpeg -hwaccel vaapi -hwaccel_device /dev/dri/renderD128 \
  -i input.mp4 \
  -c:v h264_vaapi -quality 7 \
  output.mp4
```

### Multi-threading Configuration

```bash
# Optimize thread usage
export FFMPEG_THREADS=auto  # Auto-detect optimal threads

# Or set manually based on cores
export FFMPEG_THREADS=4     # For 4-core systems

# FFmpeg threading options
ffmpeg -threads 4 \
  -thread_type slice+frame \
  -i input.mp4 \
  output.mp4
```

### Border Detection Optimization

```bash
# Reduce detection samples for speed
export ORN_CROP_PROBES=3      # Minimum: 3 probes
export ORN_CROP_CLIP_SECS=2   # Shorter clips for detection

# Or increase for accuracy
export ORN_CROP_PROBES=10     # More accurate, slower
export ORN_CROP_CLIP_SECS=10  # Longer clips for better detection
```

### Codec-Specific Optimizations

```bash
# H.264 specific tuning
export ORN_CROP_TUNE=film      # For movies
export ORN_CROP_TUNE=animation # For animated content
export ORN_CROP_TUNE=zerolatency # For live streaming

# Additional FFmpeg flags
export FFMPEG_EXTRA_FLAGS="-movflags +faststart" # Fast streaming start
```

## Queue Processing Optimization

### RabbitMQ Configuration

```yaml
# Optimal queue settings
rabbitmq:
  prefetch_count: 1        # Process one message at a time
  heartbeat_interval: 600  # 10 minutes for long processing
  connection_timeout: 30   # 30 seconds connection timeout
  
  # Queue declaration
  queue_arguments:
    x-max-priority: 10     # Enable priority queue
    x-message-ttl: 86400000 # 24 hour TTL
    x-max-length: 10000    # Max queue size
```

### Batch Processing

```python
# Process multiple videos in parallel
from concurrent.futures import ThreadPoolExecutor

class BatchProcessor:
    def __init__(self, max_workers=3):
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
    
    def process_batch(self, messages):
        futures = []
        for message in messages:
            future = self.executor.submit(self.process_video, message)
            futures.append(future)
        return futures
```

### Priority Processing

```python
# Implement priority-based processing
def get_message_priority(message):
    """Calculate message priority based on criteria."""
    priority = 5  # Default medium priority
    
    # Higher priority for smaller videos
    if message.get('estimated_size_mb', 0) < 100:
        priority = 8
    
    # Lower priority for large videos
    elif message.get('estimated_size_mb', 0) > 1000:
        priority = 2
    
    # Urgent flag override
    if message.get('urgent', False):
        priority = 10
    
    return priority
```

## S3 Transfer Optimization

### Transfer Configuration

```python
from boto3.s3.transfer import TransferConfig

# Optimized transfer configuration
transfer_config = TransferConfig(
    multipart_threshold=1024 * 25,  # 25MB
    max_concurrency=10,
    multipart_chunksize=1024 * 25,
    use_threads=True,
    max_io_queue=100,
    io_chunksize=262144  # 256KB
)

# Use transfer acceleration
s3_client = boto3.client(
    's3',
    config=Config(
        s3={'use_accelerate_endpoint': True},
        max_pool_connections=50
    )
)
```

### Parallel Downloads/Uploads

```python
import asyncio
import aioboto3

async def parallel_s3_operations(operations):
    """Perform S3 operations in parallel."""
    async with aioboto3.Session().client('s3') as s3:
        tasks = []
        for op in operations:
            if op['type'] == 'download':
                task = s3.download_file(
                    op['bucket'], 
                    op['key'], 
                    op['local_path']
                )
            else:  # upload
                task = s3.upload_file(
                    op['local_path'],
                    op['bucket'],
                    op['key']
                )
            tasks.append(task)
        
        await asyncio.gather(*tasks)
```

### S3 Select for Metadata

```python
# Use S3 Select to read only video metadata
def get_video_metadata(bucket, key):
    response = s3_client.select_object_content(
        Bucket=bucket,
        Key=key,
        ExpressionType='SQL',
        Expression="SELECT * FROM S3Object[*] s WHERE s.type = 'metadata'",
        InputSerialization={'JSON': {'Type': 'LINES'}},
        OutputSerialization={'JSON': {}}
    )
    return response
```

## Memory Management

### Memory Profiling

```python
import tracemalloc
import psutil

class MemoryMonitor:
    def __init__(self):
        tracemalloc.start()
        self.process = psutil.Process()
    
    def get_memory_info(self):
        current, peak = tracemalloc.get_traced_memory()
        return {
            'current_mb': current / 1024 / 1024,
            'peak_mb': peak / 1024 / 1024,
            'rss_mb': self.process.memory_info().rss / 1024 / 1024,
            'vms_mb': self.process.memory_info().vms / 1024 / 1024
        }
    
    def cleanup(self):
        tracemalloc.stop()
        import gc
        gc.collect()
```

### Streaming Processing

```python
def process_video_streaming(input_path, output_path):
    """Process video in chunks to reduce memory usage."""
    chunk_size = 1024 * 1024  # 1MB chunks
    
    with open(input_path, 'rb') as input_file:
        with open(output_path, 'wb') as output_file:
            while True:
                chunk = input_file.read(chunk_size)
                if not chunk:
                    break
                # Process chunk
                processed_chunk = process_chunk(chunk)
                output_file.write(processed_chunk)
```

### Temporary File Management

```python
import tempfile
import atexit
import shutil

class TempFileManager:
    def __init__(self, base_dir='/tmp/video-cropper'):
        self.base_dir = base_dir
        self.temp_dirs = []
        atexit.register(self.cleanup_all)
    
    def create_temp_dir(self):
        temp_dir = tempfile.mkdtemp(dir=self.base_dir)
        self.temp_dirs.append(temp_dir)
        return temp_dir
    
    def cleanup_all(self):
        for temp_dir in self.temp_dirs:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)
```

## CPU Optimization

### Process Affinity

```python
import os
import psutil

def set_cpu_affinity(cores=None):
    """Set CPU affinity for better cache utilization."""
    p = psutil.Process()
    if cores is None:
        # Use all cores except the first one (leave for system)
        cores = list(range(1, psutil.cpu_count()))
    p.cpu_affinity(cores)
```

### Parallel Processing

```python
from multiprocessing import Pool, cpu_count

def parallel_border_detection(video_segments):
    """Detect borders in parallel for multiple segments."""
    num_workers = min(cpu_count() - 1, len(video_segments))
    
    with Pool(processes=num_workers) as pool:
        results = pool.map(detect_borders_single, video_segments)
    
    return aggregate_results(results)
```

### CPU Governor Settings

```bash
# Set CPU governor for performance (Linux)
sudo cpupower frequency-set -g performance

# Or for power saving
sudo cpupower frequency-set -g powersave

# Check current governor
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor
```

## Container Optimization

### Multi-stage Docker Build

```dockerfile
# Dockerfile with optimization
FROM python:3.9-slim as builder

# Install build dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --user --no-cache-dir -r requirements.txt

# Runtime stage
FROM python:3.9-slim

# Install runtime dependencies only
RUN apt-get update && apt-get install -y \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Copy Python packages from builder
COPY --from=builder /root/.local /root/.local

# Copy application
COPY . /app
WORKDIR /app

# Run as non-root user
USER 1000:1000

ENV PATH=/root/.local/bin:$PATH
CMD ["python3", "-m", "main"]
```

### Container Resource Limits

```yaml
resources:
  requests:
    memory: "1Gi"
    cpu: "1000m"
    ephemeral-storage: "5Gi"
  limits:
    memory: "2Gi"
    cpu: "2000m"
    ephemeral-storage: "10Gi"
```

### Image Size Optimization

```bash
# Use slim base images
FROM python:3.9-slim  # ~150MB vs ~900MB for full image

# Clean up after installations
RUN apt-get update && apt-get install -y ffmpeg \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Use .dockerignore
echo "*.pyc
__pycache__
.git
.env
tests/
docs/" > .dockerignore
```

## Kubernetes Tuning

### Node Selection and Affinity

```yaml
spec:
  nodeSelector:
    node-type: compute-optimized
  
  affinity:
    nodeAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        preference:
          matchExpressions:
          - key: instance-type
            operator: In
            values:
            - c5.2xlarge
            - c5.4xlarge
```

### Pod Topology Spread

```yaml
spec:
  topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: DoNotSchedule
    labelSelector:
      matchLabels:
        app: video-cropper
```

### Quality of Service (QoS)

```yaml
# Guaranteed QoS class
spec:
  containers:
  - name: video-cropper
    resources:
      requests:
        memory: "2Gi"
        cpu: "2"
      limits:
        memory: "2Gi"  # Same as requests
        cpu: "2"        # Same as requests
```

### Init Containers for Pre-warming

```yaml
spec:
  initContainers:
  - name: cache-warmer
    image: busybox
    command: ['sh', '-c', 'echo "Warming up cache..."']
    volumeMounts:
    - name: cache
      mountPath: /cache
```

## Database and Cache Optimization

### Redis Caching

```python
import redis
import pickle

class VideoMetadataCache:
    def __init__(self):
        self.redis_client = redis.Redis(
            host='redis.cache.svc.cluster.local',
            port=6379,
            db=0,
            decode_responses=False
        )
    
    def get_cached_detection(self, video_hash):
        """Get cached border detection results."""
        key = f"borders:{video_hash}"
        cached = self.redis_client.get(key)
        if cached:
            return pickle.loads(cached)
        return None
    
    def cache_detection(self, video_hash, borders, ttl=3600):
        """Cache border detection results."""
        key = f"borders:{video_hash}"
        self.redis_client.setex(
            key, 
            ttl, 
            pickle.dumps(borders)
        )
```

### Connection Pooling

```python
from redis import ConnectionPool

# Create connection pool
pool = ConnectionPool(
    host='redis.cache.svc.cluster.local',
    port=6379,
    max_connections=50,
    socket_keepalive=True,
    socket_keepalive_options={
        1: 1,  # TCP_KEEPIDLE
        2: 1,  # TCP_KEEPINTVL
        3: 3,  # TCP_KEEPCNT
    }
)

redis_client = redis.Redis(connection_pool=pool)
```

## Monitoring and Profiling

### Performance Metrics Collection

```python
import time
from prometheus_client import Histogram, Counter, Gauge

# Define metrics
processing_time = Histogram(
    'video_processing_duration_seconds',
    'Time spent processing video',
    buckets=[10, 30, 60, 120, 300, 600]
)

memory_usage = Gauge(
    'video_processor_memory_bytes',
    'Current memory usage'
)

@processing_time.time()
def process_video(video_path):
    """Process video with metrics collection."""
    start_time = time.time()
    
    try:
        result = crop_video(video_path)
        return result
    finally:
        # Update memory metric
        memory_usage.set(psutil.Process().memory_info().rss)
```

### Profiling Tools

```python
# CPU profiling
import cProfile
import pstats

def profile_function(func):
    def wrapper(*args, **kwargs):
        profiler = cProfile.Profile()
        profiler.enable()
        result = func(*args, **kwargs)
        profiler.disable()
        
        stats = pstats.Stats(profiler)
        stats.sort_stats('cumulative')
        stats.print_stats(20)
        
        return result
    return wrapper

# Memory profiling
from memory_profiler import profile

@profile
def memory_intensive_function():
    # Your code here
    pass
```

### Performance Testing

```bash
# Load testing with locust
from locust import HttpUser, task, between

class VideoCropperUser(HttpUser):
    wait_time = between(1, 3)
    
    @task
    def process_video(self):
        self.client.post("/process", json={
            "video_id": "test_001",
            "input_s3_key": "test/video.mp4"
        })

# Run load test
locust -f locustfile.py --host=http://localhost:8080
```

## Performance Tuning Checklist

### Development Environment
- [ ] Profile code for bottlenecks
- [ ] Optimize FFmpeg settings for use case
- [ ] Implement caching where appropriate
- [ ] Use connection pooling
- [ ] Minimize memory allocations

### Testing Environment
- [ ] Load test with realistic workloads
- [ ] Monitor resource usage under load
- [ ] Test with various video sizes/formats
- [ ] Validate performance metrics
- [ ] Test failover scenarios

### Production Environment
- [ ] Enable hardware acceleration if available
- [ ] Configure optimal resource limits
- [ ] Set up horizontal pod autoscaling
- [ ] Implement circuit breakers
- [ ] Configure monitoring and alerting
- [ ] Enable performance metrics collection
- [ ] Set up distributed tracing
- [ ] Configure CDN for S3 if needed
- [ ] Implement request prioritization
- [ ] Set up performance SLOs

## Best Practices Summary

1. **Start with Profiling**: Always profile before optimizing
2. **Measure Impact**: Benchmark before and after changes
3. **Optimize Hot Paths**: Focus on the most frequent operations
4. **Cache Strategically**: Cache expensive computations
5. **Parallelize When Possible**: Use multiple cores effectively
6. **Monitor Continuously**: Set up comprehensive monitoring
7. **Test at Scale**: Performance test with production-like loads
8. **Document Changes**: Keep track of optimization decisions
9. **Balance Trade-offs**: Consider quality vs speed trade-offs
10. **Review Regularly**: Performance requirements change over time
