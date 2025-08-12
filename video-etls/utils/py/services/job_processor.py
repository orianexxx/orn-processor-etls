#!/usr/bin/env python3
"""
Generic Job Processor Module for ETL Services

A reusable job processor with lifecycle management, health checks, and metrics collection.
Each ETL service can inherit from this and implement the abstract methods.
"""

import os
import sys
import signal
import time
import threading
import logging
from typing import Optional, Dict, Any, Callable, Protocol, runtime_checkable
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
import traceback
from abc import ABC, abstractmethod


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


@runtime_checkable
class MessageProcessor(Protocol):
    """Protocol for message processing implementations"""
    
    def process_message(self, message_body: Dict[str, Any]) -> bool:
        """
        Process a single message
        
        Args:
            message_body: Parsed message body
            
        Returns:
            bool: True if processing succeeded, False otherwise
        """
        ...
    
    def initialize(self) -> None:
        """Initialize the message processor (optional)"""
        ...
    
    def cleanup(self) -> None:
        """Clean up resources (optional)"""
        ...


@runtime_checkable
class QueueClient(Protocol):
    """Protocol for queue client implementations"""
    
    def receive_message(self, queue_url: str, max_messages: int = 1, 
                       wait_time_seconds: int = 10, visibility_timeout: int = 300) -> Dict[str, Any]:
        """Receive messages from queue"""
        ...
    
    def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        """Delete message from queue"""
        ...


@runtime_checkable
class ETLConfig(Protocol):
    """Protocol for ETL configuration"""
    
    @property
    def queue_url(self) -> str:
        """Queue URL for message processing"""
        ...
    
    @property
    def health_check_port(self) -> int:
        """Port for health check server"""
        ...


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


class GenericJobProcessor:
    """
    Generic job processor with lifecycle management
    
    Features:
    - Configurable message limit
    - Graceful shutdown handling
    - Health check endpoints
    - Metrics collection
    - Resource cleanup
    - Pluggable message processing
    - Pluggable queue client
    """
    
    def __init__(
        self, 
        config: ETLConfig, 
        queue_client: QueueClient,
        message_processor: MessageProcessor,
        message_limit: Optional[int] = None,
        service_name: str = "generic-etl"
    ):
        """
        Initialize job processor
        
        Args:
            config: Configuration object implementing ETLConfig protocol
            queue_client: Queue client implementing QueueClient protocol
            message_processor: Message processor implementing MessageProcessor protocol
            message_limit: Optional limit on number of messages to process
            service_name: Name of the service for logging
        """
        self.config = config
        self.queue_client = queue_client
        self.message_processor = message_processor
        self.message_limit = message_limit
        self.service_name = service_name
        self.logger = logging.getLogger(f"{__name__}.{service_name}")
        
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
        
        self.logger.info(f"{service_name} JobProcessor initialized with message_limit={message_limit}")
    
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
        """Initialize message processor and start health server"""
        try:
            self.logger.info("Initializing resources...")
            
            # Initialize message processor
            if hasattr(self.message_processor, 'initialize'):
                self.message_processor.initialize()
            
            # Start health check server
            self._start_health_server()
            
            self.logger.info("Resources initialized successfully")
            
        except Exception as e:
            self.logger.error(f"Failed to initialize resources: {str(e)}")
            raise
    
    def _start_health_server(self):
        """Start HTTP server for health checks"""
        try:
            health_port = getattr(self.config, 'health_check_port', 8080)
            if isinstance(health_port, str):
                health_port = int(health_port)
            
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
        self.logger.info(f"Starting {self.service_name} job processor...")
        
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
                # Receive message from queue
                messages = self.queue_client.receive_message(
                    queue_url=self.config.queue_url,
                    max_messages=1,
                    wait_time_seconds=10,  # Long polling
                    visibility_timeout=300  # 5 minutes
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
                    
                    # Process through message processor
                    success = self.message_processor.process_message(body)
                    
                    # Update metrics
                    processing_time = time.time() - start_time
                    self.metrics.update_processing_time(processing_time)
                    
                    if success:
                        # Delete message from queue
                        self.queue_client.delete_message(
                            queue_url=self.config.queue_url,
                            receipt_handle=message['ReceiptHandle']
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
                    self.queue_client.delete_message(
                        queue_url=self.config.queue_url,
                        receipt_handle=message['ReceiptHandle']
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
            
            # Clean up message processor
            if hasattr(self.message_processor, 'cleanup'):
                self.message_processor.cleanup()
            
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
            self.queue_client is not None and
            self.message_processor is not None
        )
    
    def get_metrics(self) -> Dict[str, Any]:
        """
        Get current metrics
        
        Returns:
            Dict: Current metrics as dictionary
        """
        return {
            "service": self.service_name,
            "status": {
                "health": self.get_health_status().value,
                "ready": self.is_ready(),
                "running": self.is_running,
                "shutdown_requested": self.shutdown_requested
            },
            "metrics": self.metrics.to_dict()
        }


class SimpleETLConfig:
    """Simple implementation of ETLConfig for basic use cases"""
    
    def __init__(self, queue_url: str, health_check_port: int = 8080):
        self._queue_url = queue_url
        self._health_check_port = health_check_port
    
    @property
    def queue_url(self) -> str:
        return self._queue_url
    
    @property
    def health_check_port(self) -> int:
        return self._health_check_port 