# Troubleshooting Guide

This guide covers common issues with the Video Cropper ETL Service and their solutions.

## Table of Contents

1. [Service Won't Start](#service-wont-start)
2. [Processing Failures](#processing-failures)
3. [Performance Issues](#performance-issues)
4. [Queue Connection Problems](#queue-connection-problems)
5. [S3 Access Issues](#s3-access-issues)
6. [Border Detection Problems](#border-detection-problems)
7. [Memory and Resource Issues](#memory-and-resource-issues)
8. [Kubernetes Deployment Issues](#kubernetes-deployment-issues)
9. [DLQ Accumulation](#dlq-accumulation)
10. [Debugging Tools](#debugging-tools)

## Service Won't Start

### Symptom: Service exits immediately after starting

**Check environment variables:**
```bash
# Verify required variables are set
python3 -c "from config import AppConfig; AppConfig.from_env()"
```

**Common causes:**
1. Missing required environment variables (INPUT_PATH, OUTPUT_PATH)
2. Invalid configuration values
3. Port 8080 already in use (health server)

**Solution:**
```bash
# Check .env file exists and is properly formatted
cat .env

# Ensure all required variables are set
export INPUT_PATH=/path/to/input
export OUTPUT_PATH=/path/to/output

# Check port availability
lsof -i :8080
```

### Symptom: ImportError or ModuleNotFoundError

**Solution:**
```bash
# Install required packages
pip install -r requirements.txt

# Verify utils directory is accessible
export PYTHONPATH=$PYTHONPATH:/path/to/utils/py
```

## Processing Failures

### Symptom: All videos failing validation

**Check path validation:**
```python
# Test path validation
python3 py/test_s3_validation.py
```

**Common causes:**
1. Invalid platform in S3 path
2. Invalid characters in video code
3. Path traversal attempts

**Solution:**
```python
# Valid path format: platform/code/video.mp4
# Valid platforms: youtube, vimeo, instagram, tiktok, facebook, twitter, custom
# Valid code: alphanumeric, underscore, hyphen only

# Example valid paths:
"youtube/dQw4w9WgXcQ/video.mp4"
"instagram/reel_123456/video.mp4"
```

### Symptom: FFmpeg errors during processing

**Check FFmpeg installation:**
```bash
ffmpeg -version
```

**Common FFmpeg errors and solutions:**

1. **"No such filter: 'cropdetect'"**
   ```bash
   # Install FFmpeg with all filters
   apt-get update && apt-get install -y ffmpeg
   ```

2. **"Invalid encoder 'libx264'"**
   ```bash
   # Install FFmpeg with x264 support
   apt-get install -y ffmpeg libx264-dev
   ```

3. **"Cannot allocate memory"**
   - Increase container memory limits
   - Reduce ORN_CROP_CLIP_SECS to process smaller segments

### Symptom: Videos processed but not cropped

**Check detection parameters:**
```bash
# Adjust threshold for border detection
export ORN_CROP_DETECT_ARGS="24:16:0"  # threshold:min_count:reset

# Lower threshold for more aggressive detection
export ORN_CROP_DETECT_ARGS="16:8:0"
```

## Performance Issues

### Symptom: Slow video processing

**Diagnosis:**
```bash
# Check processing metrics
curl http://localhost:8080/metrics | grep processing_duration

# Check current processing status
curl http://localhost:8080/status
```

**Solutions:**

1. **Optimize FFmpeg settings:**
   ```bash
   # Use faster preset
   export ORN_CROP_PRESET=fast  # Options: ultrafast, superfast, veryfast, faster, fast, medium, slow, slower, veryslow
   
   # Reduce quality for faster processing
   export ORN_CROP_CQ=28  # Higher value = lower quality, faster processing
   
   # Enable hardware acceleration
   export ORN_CROP_HWACCEL=cuda  # or vaapi, qsv, depending on hardware
   ```

2. **Reduce probe count:**
   ```bash
   # Fewer probes = faster detection, potentially less accurate
   export ORN_CROP_PROBES=3  # Default: 5
   ```

3. **Parallel processing:**
   ```bash
   # Increase worker count (Kubernetes)
   kubectl scale deployment video-cropper --replicas=5
   ```

### Symptom: High latency in S3 operations

**Solutions:**

1. **Enable S3 transfer acceleration:**
   ```bash
   export S3_USE_ACCELERATE_ENDPOINT=true
   ```

2. **Use regional endpoint:**
   ```bash
   export AWS_REGION=us-east-1  # Use region closest to S3 bucket
   ```

3. **Implement S3 connection pooling:**
   ```python
   # In s3_client.py
   from botocore.config import Config
   
   config = Config(
       max_pool_connections=50,
       retries={'max_attempts': 3}
   )
   ```

## Queue Connection Problems

### Symptom: Cannot connect to RabbitMQ

**Diagnosis:**
```bash
# Test RabbitMQ connection
python3 -c "
import pika
connection = pika.BlockingConnection(
    pika.ConnectionParameters('localhost', 5672, '/', 
    pika.PlainCredentials('guest', 'guest'))
)
print('Connected successfully')
"
```

**Common causes and solutions:**

1. **Connection refused:**
   ```bash
   # Check RabbitMQ is running
   docker ps | grep rabbitmq
   
   # Start RabbitMQ if needed
   docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:3-management
   ```

2. **Authentication failure:**
   ```bash
   # Verify credentials
   export RABBITMQ_USERNAME=correct_username
   export RABBITMQ_PASSWORD=correct_password
   ```

3. **Network issues (Kubernetes):**
   ```yaml
   # Check service discovery
   kubectl get svc rabbitmq -n messaging
   
   # Use full DNS name
   export RABBITMQ_HOST=rabbitmq.messaging.svc.cluster.local
   ```

### Symptom: Messages not being consumed

**Check queue status:**
```bash
# Via management UI
curl -u guest:guest http://localhost:15672/api/queues/%2F/video-cropper

# Check consumer count
rabbitmqctl list_consumers
```

**Solutions:**
1. Verify queue exists and has messages
2. Check queue bindings are correct
3. Ensure service has consumer permissions

## S3 Access Issues

### Symptom: Access Denied errors

**Verify AWS credentials:**
```bash
# Test S3 access
aws s3 ls s3://oriane-contents/ --profile default

# Check IAM permissions
aws iam get-user --profile default
```

**Required S3 permissions:**
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:GetObjectVersion"
      ],
      "Resource": "arn:aws:s3:::oriane-contents/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:PutObjectAcl"
      ],
      "Resource": "arn:aws:s3:::oriane-crops/*"
    },
    {
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": [
        "arn:aws:s3:::oriane-contents",
        "arn:aws:s3:::oriane-crops"
      ]
    }
  ]
}
```

### Symptom: S3 bucket not found

**Solutions:**
1. Verify bucket names in configuration
2. Check bucket region matches AWS_REGION
3. Ensure buckets exist:
   ```bash
   aws s3api head-bucket --bucket oriane-contents
   aws s3api head-bucket --bucket oriane-crops
   ```

## Border Detection Problems

### Symptom: Borders not detected correctly

**Debug border detection:**
```bash
# Enable debug logging
export LOG_LEVEL=DEBUG

# Run single video test
python3 -c "
from border_crop import BorderCropProcessor
processor = BorderCropProcessor()
result = processor.detect_borders('test_video.mp4')
print(result)
"
```

**Tuning detection parameters:**

1. **For videos with subtle borders:**
   ```bash
   # Lower threshold for more sensitive detection
   export ORN_CROP_DETECT_ARGS="16:8:0"
   ```

2. **For noisy videos:**
   ```bash
   # Higher threshold to avoid false positives
   export ORN_CROP_DETECT_ARGS="32:20:0"
   ```

3. **Increase probe count for accuracy:**
   ```bash
   export ORN_CROP_PROBES=10  # More samples for better detection
   ```

### Symptom: Over-cropping (cutting actual content)

**Solutions:**
```bash
# Increase safe margin
export ORN_CROP_SAFE_MARGIN=8  # Default: 4

# Increase confidence threshold
export CONFIDENCE_THRESHOLD=0.98  # Default: 0.95
```

## Memory and Resource Issues

### Symptom: Out of memory errors

**Monitor memory usage:**
```bash
# Check container memory
docker stats video-cropper

# In Kubernetes
kubectl top pod video-cropper-xxxxx
```

**Solutions:**

1. **Increase memory limits:**
   ```yaml
   # Kubernetes deployment
   resources:
     limits:
       memory: 4Gi
     requests:
       memory: 2Gi
   ```

2. **Process smaller chunks:**
   ```bash
   # Reduce clip size for detection
   export ORN_CROP_CLIP_SECS=2  # Default: 5
   ```

3. **Clean temp files:**
   ```bash
   # Set custom temp directory with more space
   export TMP_DIR=/mnt/large-disk/tmp
   export CROP_TMP_DIR=/mnt/large-disk/tmp
   ```

### Symptom: Disk space issues

**Check disk usage:**
```bash
# Check temp directory
df -h /tmp

# Find large temp files
find /tmp -type f -size +100M -name "*.mp4"
```

**Solutions:**
1. Clean up temp files regularly
2. Mount larger volume for temp directory
3. Implement automatic cleanup in code

## Kubernetes Deployment Issues

### Symptom: Pods keep restarting

**Check pod logs:**
```bash
kubectl logs video-cropper-xxxxx -n video-processing
kubectl describe pod video-cropper-xxxxx -n video-processing
```

**Common causes:**

1. **Liveness probe failing:**
   ```yaml
   # Adjust probe settings
   livenessProbe:
     httpGet:
       path: /health
       port: 8080
     initialDelaySeconds: 30  # Give more time to start
     periodSeconds: 30
     timeoutSeconds: 5
     failureThreshold: 3
   ```

2. **Readiness probe too aggressive:**
   ```yaml
   readinessProbe:
     httpGet:
       path: /ready
       port: 8080
     initialDelaySeconds: 20
     periodSeconds: 10
   ```

### Symptom: Service not accessible

**Check service and endpoints:**
```bash
kubectl get svc video-cropper -n video-processing
kubectl get endpoints video-cropper -n video-processing
```

**Solutions:**
1. Verify selector labels match pod labels
2. Check NetworkPolicy allows traffic
3. Ensure service port configuration is correct

## DLQ Accumulation

### Symptom: Messages accumulating in DLQ

**Inspect DLQ messages:**
```bash
# View DLQ messages
rabbitmqctl list_queues name messages messages_ready messages_unacknowledged

# Sample DLQ message
rabbitmq-plugins enable rabbitmq_management
curl -u guest:guest http://localhost:15672/api/queues/%2F/video-cropper-dlq/get
```

**Common DLQ reasons and solutions:**

1. **Validation errors:**
   - Check message format matches expected schema
   - Verify S3 paths are valid

2. **Processing timeouts:**
   - Increase processing timeout
   - Check for stuck FFmpeg processes

3. **Repeated failures:**
   - Check error patterns in logs
   - May indicate systematic issue

**Reprocess DLQ messages:**
```python
# Script to move messages back to main queue
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
channel = connection.channel()

# Move messages from DLQ to main queue
channel.queue_bind(
    exchange='',
    queue='video-cropper',
    routing_key='video-cropper-dlq'
)
```

## Debugging Tools

### Enable verbose logging

```bash
# Maximum verbosity
export LOG_LEVEL=DEBUG

# FFmpeg verbose output
export FFMPEG_LOGLEVEL=debug
```

### Test individual components

```python
# Test S3 access
from s3_client import S3Client
client = S3Client()
client.download_file('oriane-contents', 'test/path/video.mp4', '/tmp/test.mp4')

# Test message handler
from message_handler import MessageHandler
handler = MessageHandler()
handler.validate_message({'video_id': 'test', 'input_s3_key': 'youtube/test/video.mp4'})

# Test border detection
from border_crop import BorderCropProcessor
processor = BorderCropProcessor()
borders = processor.detect_borders('/tmp/test.mp4')
print(f"Detected borders: {borders}")
```

### Performance profiling

```python
# Add profiling to main.py
import cProfile
import pstats

profiler = cProfile.Profile()
profiler.enable()

# ... process video ...

profiler.disable()
stats = pstats.Stats(profiler).sort_stats('cumulative')
stats.print_stats(20)  # Top 20 time-consuming functions
```

### Health check debugging

```bash
# Check all health endpoints
for endpoint in health ready status metrics; do
  echo "=== /$endpoint ==="
  curl -s http://localhost:8080/$endpoint | python3 -m json.tool
done
```

### Container debugging

```bash
# Enter running container
docker exec -it video-cropper /bin/bash

# In Kubernetes
kubectl exec -it video-cropper-xxxxx -n video-processing -- /bin/bash

# Check running processes
ps aux | grep ffmpeg

# Check network connectivity
nc -zv rabbitmq 5672
nc -zv s3.amazonaws.com 443
```

## Common Error Messages

### "Failed to parse S3 path"
- **Cause:** Invalid S3 key format
- **Solution:** Ensure path follows pattern: `platform/code/filename`

### "Platform not recognized"
- **Cause:** Invalid platform value
- **Solution:** Use one of: youtube, vimeo, instagram, tiktok, facebook, twitter, custom

### "Code contains invalid characters"
- **Cause:** Special characters in video code
- **Solution:** Use only alphanumeric, underscore, and hyphen

### "Connection to RabbitMQ lost"
- **Cause:** Network issue or RabbitMQ restart
- **Solution:** Service will auto-reconnect; check network stability

### "S3 upload failed: RequestTimeout"
- **Cause:** Network issues or large file
- **Solution:** Increase S3 timeout or use multipart upload

### "Border detection confidence too low"
- **Cause:** Unclear or inconsistent borders
- **Solution:** Adjust detection parameters or process manually

## Preventive Measures

1. **Regular monitoring:**
   - Set up alerts for high failure rates
   - Monitor queue depths
   - Track processing times

2. **Capacity planning:**
   - Monitor resource usage trends
   - Scale before hitting limits
   - Plan for peak loads

3. **Testing:**
   - Test with various video formats
   - Validate path handling
   - Load testing before production

4. **Documentation:**
   - Keep runbooks updated
   - Document custom configurations
   - Maintain change log

## Getting Help

If issues persist after trying these solutions:

1. Check application logs for detailed error messages
2. Review recent configuration changes
3. Consult monitoring dashboards for patterns
4. Contact the development team with:
   - Error messages and stack traces
   - Steps to reproduce
   - Environment configuration
   - Sample problematic video (if applicable)
