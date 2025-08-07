#!/usr/bin/env python3
"""
Job Processor Module for Video Cropper ETL

Handles message processing with lifecycle management, health checks, and metrics collection.
"""

import os
import sys
import signal
import time
import threading
import logging
from typing import Optional, Dict, Any, Callable
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
import traceback

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py.aws_clients import AWSClients
from py.message_handler import MessageHandler
from py.config import Config


class HealthStatus(Enum):
    """Health check status enum"""
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    DEGRADED = "degraded"


@dataclass
class ProcessingMetrics:
    """Metrics collection for monitoring"""
    messages_processed: int = 0
    messages_failed: int = 0
    messages_skipped: int = 0
    total_processing_time: float = 0.0
    last_message_timestamp: Optional[datetime] = None
    start_time: datetime = field(default_factory=datetime.now)
    
    # Performance metrics
    min_processing_time: Optional[float] = None
    max_processing_time: Optional[float] = None
    avg_processing_time: float = 0.0
    
    # Error tracking
    last_error: Optional[str] = None
    last_error_timestamp: Optional[datetime] = None
    consecutive_failures: int = 0
    
    def update_processing_time(self, duration: float):
        """Update processing time metrics"""
        self.total_processing_time += duration
        
        if self.min_processing_time is None or duration < self.min_processing_time:
            self.min_processing_time = duration
            
        if self.max_processing_time is None or duration > self.max_processing_time:
            self.max_processing_time = duration
            
        total_messages = self.messages_processed + self.messages_failed
        if total_messages > 0:
            self.avg_processing_time = self.total_processing_time / total_messages
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary for JSON serialization"""
        uptime = (datetime.now() - self.start_time).total_seconds()
        
        return {
            "messages": {
                "processed": self.messages_processed,
                "failed": self.messages_failed,
                "skipped": self.messages_skipped,
                "total": self.messages_processed + self.messages_failed + self.messages_skipped
            },
            "performance": {
                "total_processing_time_seconds": round(self.total_processing_time, 2),
                "min_processing_time_seconds": round(self.min_processing_time, 3) if self.min_processing_time else None,
                "max_processing_time_seconds": round(self.max_processing_time, 3) if self.max_processing_time else None,
                "avg_processing_time_seconds": round(self.avg_processing_time, 3),
                "uptime_seconds": round(uptime, 2)
            },
            "errors": {
                "consecutive_failures": self.consecutive_failures,
                "last_error": self.last_error,
                "last_error_timestamp": self.last_error_timestamp.isoformat() if self.last_error_timestamp else None
            },
            "timestamps": {
                "start_time": self.start_time.isoformat(),
                "last_message": self.last_message_timestamp.isoformat() if self.last_message_timestamp else None
            }
        }


class HealthCheckHandler(BaseHTTPRequestHandler):
    """HTTP handler for health check endpoints"""
    
    def __init__(self, job_processor, *args, **kwargs):
        self.job_processor = job_processor
        super().__init__(*args, **kwargs)
    
    def log_message(self, format, *args):
        """Override to reduce health check logging noise"""
        if '/healthz' not in args[0] and '/readyz' not in args[0]:
            super().log_message(format, *args)
    
    def do_GET(self):
        """Handle GET requests for health checks"""
        if self.path == '/healthz':
            self._handle_liveness()
        elif self.path == '/readyz':
            self._handle_readiness()
        elif self.path == '/metrics':
            self._handle_metrics()
        else:
            self.send_error(404, "Not Found")
    
    def _handle_liveness(self):
        """Kubernetes liveness probe endpoint"""
        status = self.job_processor.get_health_status()
        
        if status == HealthStatus.HEALTHY:
            self._send_json_response(200, {"status": "ok", "alive": True})
        else:
            self._send_json_response(503, {"status": "unhealthy", "alive": False})
    
    def _handle_readiness(self):
        """Kubernetes readiness probe endpoint"""
        is_ready = self.job_processor.is_ready()
        
        if is_ready:
            self._send_json_response(200, {"status": "ready", "ready": True})
        else:
            self._send_json_response(503, {"status": "not_ready", "ready": False})
    
    def _handle_metrics(self):
        """Metrics endpoint for monitoring"""
        metrics = self.job_processor.get_metrics()
        self._send_json_response(200, metrics)
    
    def _send_json_response(self, code: int, data: Dict[str, Any]):
        """Send JSON response"""
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


class JobProcessor:
    """
    Main job processor class with lifecycle management
    
    Features:
    - Configurable message limit
    - Graceful shutdown handling
    - Health check endpoints
    - Metrics collection
    - Resource cleanup
    """
    
    def __init__(self, config: Config, message_limit: Optional[int] = None):
        """
        Initialize job processor
        
        Args:
            config: Configuration object
            message_limit: Optional limit on number of messages to process
        """
        self.config = config
        self.message_limit = message_limit
        self.logger = logging.getLogger(__name__)
        
        # Initialize components
        self.aws_clients = None
        self.message_handler = None
        
        # Processing state
        self.is_running = False
        self.shutdown_requested = False
        self.current_message = None
        self.processing_lock = threading.Lock()
        
        # Metrics
        self.metrics = ProcessingMetrics()
        
        # Health check server
        self.health_server = None
        self.health_thread = None
        
        # Signal handlers
        self._setup_signal_handlers()
        
        self.logger.info(f"JobProcessor initialized with message_limit={message_limit}")
    
    def _setup_signal_handlers(self):
        """Setup graceful shutdown signal handlers"""
        signal.signal(signal.SIGTERM, self._handle_shutdown_signal)
        signal.signal(signal.SIGINT, self._handle_shutdown_signal)
        
        self.logger.info("Signal handlers registered for SIGTERM and SIGINT")
    
    def _handle_shutdown_signal(self, signum, frame):
        """Handle shutdown signals gracefully"""
        signal_name = "SIGTERM" if signum == signal.SIGTERM else "SIGINT"
        self.logger.info(f"Received {signal_name}, initiating graceful shutdown...")
        self.shutdown_requested = True
        
        # If we're processing a message, wait for completion
        if self.current_message:
            self.logger.info("Waiting for current message processing to complete...")
    
    def initialize_resources(self):
        """Initialize AWS clients and message handler"""
        try:
            self.logger.info("Initializing resources...")
            
            # Initialize AWS clients
            self.aws_clients = AWSClients(self.config)
            self.aws_clients.initialize()
            
            # Initialize message handler
            self.message_handler = MessageHandler(self.config, self.aws_clients)
            
            # Start health check server
            self._start_health_server()
            
            self.logger.info("Resources initialized successfully")
            
        except Exception as e:
            self.logger.error(f"Failed to initialize resources: {str(e)}")
            raise
    
    def _start_health_server(self):
        """Start HTTP server for health checks"""
        try:
            health_port = int(os.getenv('HEALTH_CHECK_PORT', '8080'))
            
            # Create handler with reference to self
            handler = lambda *args, **kwargs: HealthCheckHandler(self, *args, **kwargs)
            
            self.health_server = HTTPServer(('0.0.0.0', health_port), handler)
            
            # Run server in separate thread
            self.health_thread = threading.Thread(
                target=self.health_server.serve_forever,
                daemon=True
            )
            self.health_thread.start()
            
            self.logger.info(f"Health check server started on port {health_port}")
            
        except Exception as e:
            self.logger.warning(f"Failed to start health check server: {str(e)}")
    
    def run(self):
        """Main processing loop"""
        self.is_running = True
        self.logger.info("Starting job processor...")
        
        try:
            # Initialize resources
            self.initialize_resources()
            
            # Main processing loop
            while not self.shutdown_requested:
                # Check message limit
                if self._should_stop_processing():
                    self.logger.info("Message limit reached, stopping processing")
                    break
                
                # Process next message
                if not self._process_next_message():
                    # No messages available, wait before retry
                    self._wait_for_messages()
            
            self.logger.info("Processing loop completed")
            
        except Exception as e:
            self.logger.error(f"Fatal error in processing loop: {str(e)}")
            self.logger.error(traceback.format_exc())
            raise
            
        finally:
            self._cleanup_resources()
    
    def _should_stop_processing(self) -> bool:
        """Check if processing should stop based on message limit"""
        if self.message_limit is None:
            return False
        
        total_processed = (
            self.metrics.messages_processed + 
            self.metrics.messages_failed + 
            self.metrics.messages_skipped
        )
        
        return total_processed >= self.message_limit
    
    def _process_next_message(self) -> bool:
        """
        Process next message from queue
        
        Returns:
            bool: True if message was processed, False if no messages available
        """
        try:
            with self.processing_lock:
                # Receive message from SQS
                messages = self.aws_clients.sqs_client.receive_message(
                    QueueUrl=self.config.sqs_queue_url,
                    MaxNumberOfMessages=1,
                    WaitTimeSeconds=10,  # Long polling
                    VisibilityTimeout=300  # 5 minutes
                )
                
                if 'Messages' not in messages or not messages['Messages']:
                    return False
                
                message = messages['Messages'][0]
                self.current_message = message
                
                # Process message with timing
                start_time = time.time()
                
                try:
                    self.logger.info(f"Processing message: {message['MessageId']}")
                    
                    # Parse message body
                    body = json.loads(message['Body'])
                    
                    # Process through message handler
                    success = self.message_handler.process_message(body)
                    
                    # Update metrics
                    processing_time = time.time() - start_time
                    self.metrics.update_processing_time(processing_time)
                    
                    if success:
                        # Delete message from queue
                        self.aws_clients.sqs_client.delete_message(
                            QueueUrl=self.config.sqs_queue_url,
                            ReceiptHandle=message['ReceiptHandle']
                        )
                        
                        self.metrics.messages_processed += 1
                        self.metrics.consecutive_failures = 0
                        self.logger.info(f"Message processed successfully in {processing_time:.2f}s")
                    else:
                        self.metrics.messages_failed += 1
                        self.metrics.consecutive_failures += 1
                        self.logger.warning(f"Message processing failed after {processing_time:.2f}s")
                    
                    self.metrics.last_message_timestamp = datetime.now()
                    
                except json.JSONDecodeError as e:
                    self.logger.error(f"Invalid message format: {str(e)}")
                    self.metrics.messages_skipped += 1
                    
                    # Delete invalid message
                    self.aws_clients.sqs_client.delete_message(
                        QueueUrl=self.config.sqs_queue_url,
                        ReceiptHandle=message['ReceiptHandle']
                    )
                    
                except Exception as e:
                    self.logger.error(f"Error processing message: {str(e)}")
                    self.logger.error(traceback.format_exc())
                    
                    self.metrics.messages_failed += 1
                    self.metrics.consecutive_failures += 1
                    self.metrics.last_error = str(e)
                    self.metrics.last_error_timestamp = datetime.now()
                
                finally:
                    self.current_message = None
                
                return True
                
        except Exception as e:
            self.logger.error(f"Error receiving message: {str(e)}")
            self.metrics.last_error = str(e)
            self.metrics.last_error_timestamp = datetime.now()
            return False
    
    def _wait_for_messages(self):
        """Wait before checking for new messages"""
        wait_time = 5  # seconds
        self.logger.debug(f"No messages available, waiting {wait_time}s...")
        
        # Check for shutdown during wait
        for _ in range(wait_time):
            if self.shutdown_requested:
                break
            time.sleep(1)
    
    def _cleanup_resources(self):
        """Clean up resources on shutdown"""
        self.logger.info("Cleaning up resources...")
        
        try:
            # Stop health check server
            if self.health_server:
                self.health_server.shutdown()
                self.logger.info("Health check server stopped")
            
            # Clean up AWS clients
            if self.aws_clients:
                # Any AWS client cleanup if needed
                pass
            
            # Clean up message handler
            if self.message_handler:
                # Any message handler cleanup if needed
                pass
            
            self.is_running = False
            self.logger.info("Resource cleanup completed")
            
        except Exception as e:
            self.logger.error(f"Error during cleanup: {str(e)}")
    
    def get_health_status(self) -> HealthStatus:
        """
        Get current health status
        
        Returns:
            HealthStatus: Current health status
        """
        if not self.is_running:
            return HealthStatus.UNHEALTHY
        
        # Check for consecutive failures
        if self.metrics.consecutive_failures > 10:
            return HealthStatus.UNHEALTHY
        elif self.metrics.consecutive_failures > 5:
            return HealthStatus.DEGRADED
        
        # Check for recent activity
        if self.metrics.last_message_timestamp:
            time_since_last = datetime.now() - self.metrics.last_message_timestamp
            if time_since_last > timedelta(minutes=10):
                return HealthStatus.DEGRADED
        
        return HealthStatus.HEALTHY
    
    def is_ready(self) -> bool:
        """
        Check if processor is ready to handle requests
        
        Returns:
            bool: True if ready, False otherwise
        """
        return (
            self.is_running and 
            not self.shutdown_requested and
            self.aws_clients is not None and
            self.message_handler is not None
        )
    
    def get_metrics(self) -> Dict[str, Any]:
        """
        Get current metrics
        
        Returns:
            Dict: Current metrics as dictionary
        """
        return {
            "status": {
                "health": self.get_health_status().value,
                "ready": self.is_ready(),
                "running": self.is_running,
                "shutdown_requested": self.shutdown_requested
            },
            "metrics": self.metrics.to_dict()
        }


def main():
    """Main entry point"""
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger = logging.getLogger(__name__)
    
    try:
        # Load configuration
        config = Config()
        
        # Get message limit from environment
        message_limit = os.getenv('MESSAGE_LIMIT')
        if message_limit:
            message_limit = int(message_limit)
            logger.info(f"Message limit set to {message_limit}")
        
        # Create and run processor
        processor = JobProcessor(config, message_limit)
        processor.run()
        
        logger.info("Job processor completed successfully")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("Process interrupted by user")
        sys.exit(130)
        
    except Exception as e:
        logger.error(f"Fatal error: {str(e)}")
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
