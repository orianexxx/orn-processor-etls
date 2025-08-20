# Generic Job Processor for ETL Services

This directory contains a generic, reusable job processor system that can be used across all ETL services in the video processing pipeline. The system provides lifecycle management, health checks, metrics collection, and a pluggable architecture for different message processing implementations.

## Architecture Overview

The generic job processor follows a modular architecture with clear separation of concerns:

```
┌─────────────────────────────────────────────────────────────────┐
│                    GenericJobProcessor                          │
├─────────────────────────────────────────────────────────────────┤
│  • Lifecycle Management    • Health Checks                     │
│  • Metrics Collection      • Graceful Shutdown                 │
│  • Signal Handling         • Resource Cleanup                  │
└─────────────────────────────────────────────────────────────────┘
                                    │
                ┌───────────────────┼───────────────────┐
                │                   │                   │
    ┌───────────▼──────────┐ ┌──────▼──────────┐ ┌─────▼─────────┐
    │   ETLConfig          │ │  QueueClient    │ │ MessageHandler │
    │   Protocol           │ │  Protocol       │ │ Protocol       │
    ├──────────────────────┤ ├─────────────────┤ ├───────────────┤
    │ • queue_url          │ │ • receive_msg() │ │ • parse_msg() │
    │ • health_check_port  │ │ • delete_msg()  │ │ • process()   │
    └──────────────────────┘ └─────────────────┘ └───────────────┘
                │                   │                   │
        ┌───────▼───────┐   ┌───────▼───────┐   ┌───────▼───────┐
        │ BaseETLConfig │   │ SQSQueueClient│   │BaseMessageHandler│
        │VideoCropperConfig│ │RabbitMQClient │   │VideoCropperHandler│
        │VideoToFrames… │   │ MockClient    │   │VideoToFrames…   │
        │FramesToEmbed… │   └───────────────┘   │FramesToEmbed…   │
        └───────────────┘                       └───────────────┘
```

## Core Components

### 1. GenericJobProcessor

The main orchestrator that handles:

- Message polling from queues
- Lifecycle management (startup, shutdown)
- Health check HTTP server
- Metrics collection and reporting
- Error handling and retry logic
- Signal handling for graceful shutdown

### 2. Protocols (Interfaces)

#### ETLConfig Protocol

Defines the configuration interface that all ETL services must implement:

```python
@runtime_checkable
class ETLConfig(Protocol):
    @property
    def queue_url(self) -> str: ...

    @property
    def health_check_port(self) -> int: ...
```

#### QueueClient Protocol

Defines the queue interface for different queue implementations:

```python
@runtime_checkable
class QueueClient(Protocol):
    def receive_message(self, queue_url: str, ...) -> Dict[str, Any]: ...
    def delete_message(self, queue_url: str, receipt_handle: str) -> None: ...
```

#### MessageProcessor Protocol

Defines the message processing interface:

```python
@runtime_checkable
class MessageProcessor(Protocol):
    def process_message(self, message_body: Dict[str, Any]) -> bool: ...
    def initialize(self) -> None: ...
    def cleanup(self) -> None: ...
```

### 3. Base Classes

#### BaseMessageHandler

Abstract base class for message handlers with common functionality:

- Message parsing and validation
- Error handling
- Logging integration
- Optional retry logic

#### BaseETLConfig

Base configuration class with common settings:

- Queue configuration
- AWS/RabbitMQ settings
- Health check configuration
- Logging setup

## Usage Examples

### Basic ETL Service Implementation

```python
from video_etls.utils.py.services.generic_job_processor import GenericJobProcessor
from video_etls.utils.py.handlers.base_message_handler import BaseMessageHandler, BaseMessage
from video_etls.utils.py.clients.generic_queue_client import create_queue_client
from video_etls.utils.py.config.generic_config import BaseETLConfig

# 1. Define your message format
@dataclass
class MyMessage(BaseMessage):
    task_id: str
    input_data: str

    def validate(self) -> None:
        if not self.task_id:
            raise MessageValidationError("task_id is required")

# 2. Implement your message handler
class MyMessageHandler(BaseMessageHandler):
    def parse_message(self, message_data) -> BaseMessage:
        return MyMessage.from_dict(message_data)

    def process_message_content(self, message: BaseMessage) -> Any:
        # Your processing logic here
        return {"status": "completed", "result": "processed"}

# 3. Create and run the processor
def main():
    config = BaseETLConfig()
    queue_client = create_queue_client('sqs')
    message_handler = MyMessageHandler()

    processor = GenericJobProcessor(
        config=config,
        queue_client=queue_client,
        message_processor=message_handler,
        service_name="my-etl"
    )

    processor.run()
```

### Video Cropper ETL Example

```python
# See examples/video_cropper_example.py for complete implementation
from video_etls.utils.py.config.generic_config import VideoCropperConfig

config = VideoCropperConfig()
queue_client = create_queue_client('sqs', **config.get_queue_client_config())
message_handler = VideoCropperMessageHandler(config)

processor = GenericJobProcessor(
    config=config,
    queue_client=queue_client,
    message_processor=message_handler,
    service_name="video-cropper"
)

processor.run()
```

## Configuration

### Environment Variables

The system supports configuration through environment variables:

#### Common Configuration

- `QUEUE_URL`: Queue URL for message processing
- `QUEUE_TYPE`: Queue type (`sqs`, `rabbitmq`, `mock`)
- `HEALTH_CHECK_PORT`: Port for health check server (default: 8080)
- `SERVICE_NAME`: Name of the service
- `LOG_LEVEL`: Logging level (default: INFO)
- `MESSAGE_LIMIT`: Optional limit on messages to process
- `MAX_RETRIES`: Maximum retry attempts (default: 3)
- `RETRY_DELAY`: Initial retry delay in seconds (default: 1.0)

#### AWS/SQS Configuration

- `AWS_REGION`: AWS region (default: us-east-1)
- `AWS_ACCESS_KEY_ID`: AWS access key
- `AWS_SECRET_ACCESS_KEY`: AWS secret key

#### RabbitMQ Configuration

- `RABBITMQ_URL`: RabbitMQ connection URL

#### Service-Specific Configuration

Each ETL service can define its own configuration variables. See the config classes for details.

### Configuration Classes

```python
# Generic configuration
config = BaseETLConfig(
    queue_url="https://sqs.us-east-1.amazonaws.com/account/queue",
    service_name="my-etl"
)

# Video cropper specific configuration
config = VideoCropperConfig(
    input_bucket="input-videos",
    output_bucket="cropped-videos",
    ffmpeg_path="/usr/bin/ffmpeg"
)

# Video-to-frames configuration
config = VideoToFramesConfig(
    frames_per_second=1.0,
    frame_format="jpg",
    frame_quality=95
)

# Frames-to-embeddings configuration
config = FramesToEmbeddingsConfig(
    model_name="clip-vit-base-patch32",
    embedding_dimension=512,
    batch_size=32
)
```

## Health Checks and Monitoring

The job processor provides built-in health check endpoints:

### Health Check Endpoints

- `GET /healthz` - Liveness probe (Kubernetes compatible)
- `GET /readyz` - Readiness probe (Kubernetes compatible)
- `GET /metrics` - Metrics endpoint (JSON format)

### Health Status

The system reports three health states:

- `HEALTHY`: All systems operational
- `DEGRADED`: Some issues but still functional
- `UNHEALTHY`: Critical issues, not operational

### Metrics

The metrics endpoint provides detailed information:

```json
{
  "service": "video-cropper",
  "status": {
    "health": "healthy",
    "ready": true,
    "running": true,
    "shutdown_requested": false
  },
  "metrics": {
    "messages": {
      "processed": 150,
      "failed": 2,
      "skipped": 1,
      "total": 153
    },
    "performance": {
      "total_processing_time_seconds": 1250.5,
      "min_processing_time_seconds": 2.1,
      "max_processing_time_seconds": 45.3,
      "avg_processing_time_seconds": 8.2,
      "uptime_seconds": 3600
    },
    "errors": {
      "consecutive_failures": 0,
      "last_error": null,
      "last_error_timestamp": null
    }
  }
}
```

## Queue Implementations

### SQS Queue Client

For AWS SQS integration:

```python
queue_client = create_queue_client(
    client_type='sqs',
    aws_access_key_id='your-key',
    aws_secret_access_key='your-secret',
    region_name='us-east-1'
)
```

### RabbitMQ Queue Client

For RabbitMQ integration:

```python
queue_client = create_queue_client(
    client_type='rabbitmq',
    connection_url='amqp://user:pass@localhost:5672/'
)
```

### Mock Queue Client

For testing:

```python
queue_client = create_queue_client(
    client_type='mock',
    messages=[
        {"task_id": "1", "data": "test1"},
        {"task_id": "2", "data": "test2"}
    ]
)
```

## Error Handling

The system provides comprehensive error handling:

### Message Validation Errors

- Invalid messages are skipped and deleted from queue
- Validation errors are logged but don't cause retries

### Processing Errors

- Failed messages remain in queue for retry
- Configurable retry limits and backoff
- Dead letter queue support (queue-dependent)

### System Errors

- Graceful shutdown on critical errors
- Resource cleanup on exit
- Signal handling for container environments

## Deployment

### Docker

```dockerfile
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

Use `etls/python/shared` as the shared package. Import paths:

- Config helpers: `from shared.config import get_required, ConfigurationError, ...`
- Messaging: `from shared.messaging import create_mq_client`
- Storage: `from shared.storage import S3Client, JsonStorage`
- Paths: `from shared.paths import validate_platform_code, build_s3_output_path`
- Services: `from shared.services import GenericJobProcessor, HealthCheckServer`
- Logging: `from shared.logging_utils import setup_logging, StructuredLogger`
COPY your-etl-service /app/service

CMD ["python", "-m", "service.main"]
```

### Kubernetes

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: video-cropper-etl
spec:
  replicas: 3
  selector:
    matchLabels:
      app: video-cropper-etl
  template:
    metadata:
      labels:
        app: video-cropper-etl
    spec:
      containers:
        - name: video-cropper
          image: your-registry/video-cropper-etl:latest
          env:
            - name: QUEUE_URL
              value: "https://sqs.us-east-1.amazonaws.com/account/video-queue"
            - name: SERVICE_NAME
              value: "video-cropper"
          ports:
            - containerPort: 8080
              name: health
          livenessProbe:
            httpGet:
              path: /healthz
              port: 8080
            initialDelaySeconds: 30
            periodSeconds: 10
          readinessProbe:
            httpGet:
              path: /readyz
              port: 8080
            initialDelaySeconds: 5
            periodSeconds: 5
```

## Testing

### Unit Tests

```python
import unittest
from video_etls.utils.py.clients.generic_queue_client import MockQueueClient
from video_etls.utils.py.services.generic_job_processor import GenericJobProcessor

class TestMyETL(unittest.TestCase):
    def test_message_processing(self):
        # Create mock queue with test messages
        queue_client = MockQueueClient([
            {"task_id": "test1", "data": "test data"}
        ])

        # Create test configuration
        config = BaseETLConfig(
            queue_url="mock://test",
            service_name="test-etl"
        )

        # Create message handler
        handler = MyMessageHandler()

        # Create processor
        processor = GenericJobProcessor(
            config=config,
            queue_client=queue_client,
            message_processor=handler,
            message_limit=1
        )

        # Run processor
        processor.run()

        # Assert results
        self.assertEqual(processor.metrics.messages_processed, 1)
```

## Migration Guide

### From Existing Job Processor

To migrate from the previous utils paths, update imports to the `shared` package paths shown above.

1. **Update imports**:

   ```python
   # Old
   from video_etls.utils.services.job_processor import JobProcessor

   # New
   from video_etls.utils.services.generic_job_processor import GenericJobProcessor
   from video_etls.utils.handlers.base_message_handler import BaseMessageHandler
   ```

2. **Create message handler**:

   ```python
   class YourMessageHandler(BaseMessageHandler):
       def parse_message(self, message_data):
           # Your parsing logic

       def process_message_content(self, message):
           # Your processing logic
   ```

3. **Update initialization**:

   ```python
   # Old
   processor = JobProcessor(config, message_limit)

   # New
   queue_client = create_queue_client('sqs')
   message_handler = YourMessageHandler()
   processor = GenericJobProcessor(
       config, queue_client, message_handler, message_limit
   )
   ```

## Contributing

When adding new ETL services:

1. Create a message class inheriting from `BaseMessage`
2. Create a handler class inheriting from `BaseMessageHandler`
3. Add service-specific configuration to `generic_config.py`
4. Create an example in the `examples/` directory
5. Add tests for your implementation

## Troubleshooting

### Common Issues

1. **Import errors**: Ensure Python path includes the utils directory
2. **Queue connection failures**: Check queue URLs and credentials
3. **Health check failures**: Verify port availability and firewall settings
4. **Message parsing errors**: Validate message format and schema

### Debugging

Enable debug logging:

```python
config = BaseETLConfig(log_level='DEBUG')
```

Check metrics endpoint for detailed information:

```bash
curl http://localhost:8080/metrics
```
