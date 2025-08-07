# Monitoring Guide

This guide provides comprehensive information about monitoring the Video Cropper ETL Service, including available metrics, health endpoints, alerting configurations, and dashboard setup.

## Health Check Endpoints

The service exposes health check endpoints on port 8080:

### Liveness Probe
```
GET /health
```

Returns HTTP 200 when the service is alive and running:
```json
{
  "status": "healthy",
  "timestamp": "2024-01-01T12:00:00Z"
}
```

### Readiness Probe
```
GET /ready
```

Returns HTTP 200 when the service is ready to process messages:
```json
{
  "status": "ready",
  "timestamp": "2024-01-01T12:00:00Z"
}
```

### Detailed Status
```
GET /status
```

Returns comprehensive service status:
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
  "error_message": null
}
```

## Prometheus Metrics

The service exposes Prometheus-compatible metrics at:
```
GET /metrics
```

### Available Metrics

#### Processing Metrics
```prometheus
# HELP video_cropper_processed_total Total number of videos processed
# TYPE video_cropper_processed_total counter
video_cropper_processed_total{platform="youtube",status="success"} 1234
video_cropper_processed_total{platform="youtube",status="failed"} 5

# HELP video_cropper_processing_duration_seconds Time spent processing videos
# TYPE video_cropper_processing_duration_seconds histogram
video_cropper_processing_duration_seconds_bucket{le="10"} 100
video_cropper_processing_duration_seconds_bucket{le="30"} 300
video_cropper_processing_duration_seconds_bucket{le="60"} 450
video_cropper_processing_duration_seconds_bucket{le="120"} 500
video_cropper_processing_duration_seconds_bucket{le="+Inf"} 505
video_cropper_processing_duration_seconds_sum 45250
video_cropper_processing_duration_seconds_count 505

# HELP video_cropper_current_processing Current number of videos being processed
# TYPE video_cropper_current_processing gauge
video_cropper_current_processing 2
```

#### Queue Metrics
```prometheus
# HELP rabbitmq_messages_consumed_total Total messages consumed from queue
# TYPE rabbitmq_messages_consumed_total counter
rabbitmq_messages_consumed_total{queue="video-cropper"} 1500

# HELP rabbitmq_messages_published_total Total messages published to queue
# TYPE rabbitmq_messages_published_total counter
rabbitmq_messages_published_total{queue="video-cropper-output"} 1234

# HELP rabbitmq_dlq_messages_total Messages sent to Dead Letter Queue
# TYPE rabbitmq_dlq_messages_total counter
rabbitmq_dlq_messages_total{queue="video-cropper-dlq",reason="validation_error"} 10
rabbitmq_dlq_messages_total{queue="video-cropper-dlq",reason="processing_error"} 5
```

#### S3 Metrics
```prometheus
# HELP s3_operations_total Total S3 operations performed
# TYPE s3_operations_total counter
s3_operations_total{operation="download",bucket="oriane-contents",status="success"} 1234
s3_operations_total{operation="download",bucket="oriane-contents",status="failed"} 5
s3_operations_total{operation="upload",bucket="oriane-crops",status="success"} 1234
s3_operations_total{operation="upload",bucket="oriane-crops",status="failed"} 2

# HELP s3_operation_duration_seconds Time spent on S3 operations
# TYPE s3_operation_duration_seconds histogram
s3_operation_duration_seconds_bucket{operation="download",le="1"} 100
s3_operation_duration_seconds_bucket{operation="download",le="5"} 900
s3_operation_duration_seconds_bucket{operation="download",le="10"} 1200
s3_operation_duration_seconds_bucket{operation="download",le="+Inf"} 1234
```

#### Border Detection Metrics
```prometheus
# HELP border_detection_duration_seconds Time spent detecting borders
# TYPE border_detection_duration_seconds histogram
border_detection_duration_seconds_bucket{le="5"} 800
border_detection_duration_seconds_bucket{le="10"} 1100
border_detection_duration_seconds_bucket{le="30"} 1230
border_detection_duration_seconds_bucket{le="+Inf"} 1234

# HELP border_detection_confidence Border detection confidence score
# TYPE border_detection_confidence histogram
border_detection_confidence_bucket{le="0.5"} 10
border_detection_confidence_bucket{le="0.8"} 50
border_detection_confidence_bucket{le="0.95"} 900
border_detection_confidence_bucket{le="1.0"} 1234
```

#### System Metrics
```prometheus
# HELP process_cpu_seconds_total Total user and system CPU time spent in seconds
# TYPE process_cpu_seconds_total counter
process_cpu_seconds_total 12345.67

# HELP process_resident_memory_bytes Resident memory size in bytes
# TYPE process_resident_memory_bytes gauge
process_resident_memory_bytes 524288000

# HELP process_open_fds Number of open file descriptors
# TYPE process_open_fds gauge
process_open_fds 25
```

## Alert Rules

### Prometheus Alert Configuration

```yaml
groups:
  - name: video_cropper_alerts
    interval: 30s
    rules:
      # High failure rate
      - alert: HighVideoProcessingFailureRate
        expr: |
          rate(video_cropper_processed_total{status="failed"}[5m]) /
          rate(video_cropper_processed_total[5m]) > 0.05
        for: 5m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "High video processing failure rate"
          description: "{{ $value | humanizePercentage }} of videos failed processing in the last 5 minutes"

      # Processing slowdown
      - alert: SlowVideoProcessing
        expr: |
          histogram_quantile(0.95, rate(video_cropper_processing_duration_seconds_bucket[5m])) > 120
        for: 10m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "Video processing is slow"
          description: "95th percentile processing time is {{ $value }}s (threshold: 120s)"

      # DLQ accumulation
      - alert: DeadLetterQueueGrowing
        expr: |
          rate(rabbitmq_dlq_messages_total[5m]) > 1
        for: 15m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "Dead Letter Queue is growing"
          description: "{{ $value }} messages/second being sent to DLQ"

      # Service down
      - alert: VideoCropperServiceDown
        expr: up{job="video-cropper"} == 0
        for: 1m
        labels:
          severity: critical
          service: video-cropper
        annotations:
          summary: "Video Cropper service is down"
          description: "Video Cropper service has been down for more than 1 minute"

      # Memory pressure
      - alert: HighMemoryUsage
        expr: |
          process_resident_memory_bytes{job="video-cropper"} / 1024 / 1024 / 1024 > 2
        for: 5m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "High memory usage"
          description: "Service is using {{ $value }}GB of memory"

      # S3 failures
      - alert: S3OperationFailures
        expr: |
          rate(s3_operations_total{status="failed"}[5m]) > 0.5
        for: 5m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "High S3 operation failure rate"
          description: "{{ $value }} S3 operations/second are failing"

      # Queue connection issues
      - alert: RabbitMQConnectionLost
        expr: |
          rabbitmq_connection_status{job="video-cropper"} == 0
        for: 1m
        labels:
          severity: critical
          service: video-cropper
        annotations:
          summary: "Lost connection to RabbitMQ"
          description: "Video Cropper service cannot connect to RabbitMQ"

      # No processing activity
      - alert: NoVideoProcessingActivity
        expr: |
          rate(video_cropper_processed_total[10m]) == 0
          and rabbitmq_messages_consumed_total > 0
        for: 10m
        labels:
          severity: warning
          service: video-cropper
        annotations:
          summary: "No video processing activity"
          description: "No videos have been processed in the last 10 minutes despite consuming messages"
```

## Grafana Dashboard

### Dashboard JSON

```json
{
  "dashboard": {
    "title": "Video Cropper Service",
    "panels": [
      {
        "title": "Processing Rate",
        "targets": [
          {
            "expr": "rate(video_cropper_processed_total[5m])",
            "legendFormat": "{{ status }}"
          }
        ],
        "type": "graph"
      },
      {
        "title": "Processing Duration (p50, p95, p99)",
        "targets": [
          {
            "expr": "histogram_quantile(0.50, rate(video_cropper_processing_duration_seconds_bucket[5m]))",
            "legendFormat": "p50"
          },
          {
            "expr": "histogram_quantile(0.95, rate(video_cropper_processing_duration_seconds_bucket[5m]))",
            "legendFormat": "p95"
          },
          {
            "expr": "histogram_quantile(0.99, rate(video_cropper_processing_duration_seconds_bucket[5m]))",
            "legendFormat": "p99"
          }
        ],
        "type": "graph"
      },
      {
        "title": "Success Rate",
        "targets": [
          {
            "expr": "rate(video_cropper_processed_total{status=\"success\"}[5m]) / rate(video_cropper_processed_total[5m]) * 100",
            "legendFormat": "Success %"
          }
        ],
        "type": "stat",
        "unit": "percent"
      },
      {
        "title": "Current Processing",
        "targets": [
          {
            "expr": "video_cropper_current_processing",
            "legendFormat": "Videos"
          }
        ],
        "type": "gauge"
      },
      {
        "title": "DLQ Messages",
        "targets": [
          {
            "expr": "rate(rabbitmq_dlq_messages_total[5m])",
            "legendFormat": "{{ reason }}"
          }
        ],
        "type": "graph"
      },
      {
        "title": "S3 Operations",
        "targets": [
          {
            "expr": "rate(s3_operations_total[5m])",
            "legendFormat": "{{ operation }} - {{ status }}"
          }
        ],
        "type": "graph"
      },
      {
        "title": "Memory Usage",
        "targets": [
          {
            "expr": "process_resident_memory_bytes / 1024 / 1024",
            "legendFormat": "Memory (MB)"
          }
        ],
        "type": "graph"
      },
      {
        "title": "CPU Usage",
        "targets": [
          {
            "expr": "rate(process_cpu_seconds_total[5m])",
            "legendFormat": "CPU"
          }
        ],
        "type": "graph"
      }
    ]
  }
}
```

## Kubernetes Monitoring

### ServiceMonitor for Prometheus Operator

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: video-cropper
  namespace: video-processing
spec:
  selector:
    matchLabels:
      app: video-cropper
  endpoints:
    - port: health
      path: /metrics
      interval: 30s
      scrapeTimeout: 10s
```

### PodMonitor for Direct Pod Scraping

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: video-cropper
  namespace: video-processing
spec:
  selector:
    matchLabels:
      app: video-cropper
  podMetricsEndpoints:
    - port: health
      path: /metrics
      interval: 30s
```

## Logging

### Log Levels

Configure log levels via environment variable:
```bash
LOG_LEVEL=DEBUG  # DEBUG, INFO, WARNING, ERROR, CRITICAL
```

### Structured Logging Format

All logs include structured metadata:
```json
{
  "timestamp": "2024-01-01T12:00:00Z",
  "level": "INFO",
  "platform": "oriane",
  "service": "video-cropper",
  "version": "1.0.0",
  "video_id": "abc123",
  "job_id": "job-456",
  "message": "Processing started",
  "duration_ms": 45200
}
```

### Log Aggregation

For production environments, use log aggregation tools:

#### Fluentd Configuration
```yaml
<source>
  @type tail
  path /var/log/containers/video-cropper-*.log
  pos_file /var/log/video-cropper.pos
  tag video.cropper
  <parse>
    @type json
  </parse>
</source>

<filter video.cropper>
  @type record_transformer
  <record>
    service video-cropper
    namespace ${record["kubernetes"]["namespace_name"]}
    pod ${record["kubernetes"]["pod_name"]}
  </record>
</filter>

<match video.cropper>
  @type elasticsearch
  host elasticsearch.monitoring.svc.cluster.local
  port 9200
  logstash_format true
  logstash_prefix video-cropper
</match>
```

## Performance Metrics

### Key Performance Indicators (KPIs)

1. **Processing Throughput**: Videos processed per minute
2. **Success Rate**: Percentage of successfully processed videos
3. **Processing Latency**: Time from message consumption to completion
4. **Queue Depth**: Number of pending messages
5. **Error Rate**: Percentage of failed processing attempts
6. **DLQ Growth Rate**: Messages entering DLQ per minute

### SLO Targets

- **Availability**: 99.9% uptime
- **Processing Success Rate**: > 95%
- **P95 Processing Time**: < 2 minutes
- **P99 Processing Time**: < 5 minutes
- **Queue Processing Rate**: > 10 videos/minute

## Troubleshooting Metrics

### Common Issues and Metrics to Check

1. **High Processing Times**
   - Check: `video_cropper_processing_duration_seconds`
   - Check: `border_detection_duration_seconds`
   - Check: S3 operation latencies

2. **High Failure Rate**
   - Check: `video_cropper_processed_total{status="failed"}`
   - Check: DLQ message reasons
   - Check: Error logs for patterns

3. **Memory Issues**
   - Check: `process_resident_memory_bytes`
   - Check: File descriptor count
   - Check: Temp directory usage

4. **Queue Backlog**
   - Check: Queue depth metrics
   - Check: Processing rate vs arrival rate
   - Check: Current processing count

## Alerting Best Practices

1. **Alert Fatigue Prevention**
   - Set appropriate thresholds based on historical data
   - Use rate calculations over absolute values
   - Implement alert suppression during maintenance

2. **Alert Routing**
   - Critical alerts: Page on-call engineer
   - Warning alerts: Send to team Slack channel
   - Info alerts: Log to monitoring system

3. **Alert Documentation**
   - Include runbook links in alert annotations
   - Provide clear remediation steps
   - Include relevant dashboard links

4. **Alert Testing**
   - Regularly test alert firing conditions
   - Verify alert routing works correctly
   - Conduct alert response drills

## Custom Metrics Implementation

To add custom metrics, update the `health_server.py`:

```python
# Example: Add custom metric for video size
from prometheus_client import Histogram

video_size_bytes = Histogram(
    'video_cropper_input_size_bytes',
    'Size of input videos in bytes',
    buckets=[1e6, 10e6, 100e6, 500e6, 1e9]  # 1MB to 1GB
)

# Record metric during processing
video_size_bytes.observe(file_size)
```

## Monitoring Checklist

- [ ] Health endpoints accessible from Kubernetes
- [ ] Prometheus scraping metrics successfully
- [ ] Grafana dashboards configured
- [ ] Alert rules deployed and tested
- [ ] Log aggregation configured
- [ ] ServiceMonitor/PodMonitor deployed
- [ ] SLO targets defined and tracked
- [ ] Runbooks created for all alerts
- [ ] On-call rotation configured
- [ ] Regular monitoring review scheduled
