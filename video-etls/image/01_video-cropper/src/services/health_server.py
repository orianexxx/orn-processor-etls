#!/usr/bin/env python3
"""
Health check server module for video cropper service.
Provides HTTP endpoints for liveness, readiness probes and Prometheus metrics.
"""

import json
import logging
import threading
import time
from datetime import datetime
from enum import Enum
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Dict, Optional, Any
from urllib.parse import urlparse

# Configure logging
logger = logging.getLogger(__name__)


class ApplicationState(Enum):
    """Application state enumeration."""
    STARTING = "starting"
    READY = "ready"
    PROCESSING = "processing"
    UNHEALTHY = "unhealthy"
    SHUTTING_DOWN = "shutting_down"


class HealthMetrics:
    """Container for application metrics."""
    
    def __init__(self):
        self.start_time = datetime.now()
        self.processed_videos = 0
        self.failed_videos = 0
        self.current_video = None
        self.last_processed_time = None
        self.processing_time_total = 0.0
        self.processing_time_count = 0
        self.state = ApplicationState.STARTING
        self.ready = False
        self.healthy = True
        self.error_message = None
        self._lock = threading.Lock()
    
    def increment_processed(self):
        """Increment processed videos counter."""
        with self._lock:
            self.processed_videos += 1
            self.last_processed_time = datetime.now()
    
    def increment_failed(self):
        """Increment failed videos counter."""
        with self._lock:
            self.failed_videos += 1
    
    def add_processing_time(self, duration: float):
        """Add processing time for metrics calculation."""
        with self._lock:
            self.processing_time_total += duration
            self.processing_time_count += 1
    
    def get_average_processing_time(self) -> float:
        """Get average processing time."""
        with self._lock:
            if self.processing_time_count == 0:
                return 0.0
            return self.processing_time_total / self.processing_time_count
    
    def set_current_video(self, video_name: Optional[str]):
        """Set currently processing video."""
        with self._lock:
            self.current_video = video_name
            if video_name:
                self.state = ApplicationState.PROCESSING
            elif self.ready:
                self.state = ApplicationState.READY
    
    def set_ready(self, ready: bool):
        """Set application readiness state."""
        with self._lock:
            self.ready = ready
            if ready and not self.current_video:
                self.state = ApplicationState.READY
    
    def set_healthy(self, healthy: bool, error_message: Optional[str] = None):
        """Set application health state."""
        with self._lock:
            self.healthy = healthy
            self.error_message = error_message
            if not healthy:
                self.state = ApplicationState.UNHEALTHY
    
    def set_shutting_down(self):
        """Mark application as shutting down."""
        with self._lock:
            self.state = ApplicationState.SHUTTING_DOWN
            self.ready = False
    
    def get_uptime_seconds(self) -> float:
        """Get application uptime in seconds."""
        return (datetime.now() - self.start_time).total_seconds()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary."""
        with self._lock:
            return {
                "state": self.state.value,
                "ready": self.ready,
                "healthy": self.healthy,
                "processed_videos": self.processed_videos,
                "failed_videos": self.failed_videos,
                "current_video": self.current_video,
                "average_processing_time": self.get_average_processing_time(),
                "uptime_seconds": self.get_uptime_seconds(),
                "last_processed_time": self.last_processed_time.isoformat() if self.last_processed_time else None,
                "error_message": self.error_message
            }


class HealthCheckHandler(BaseHTTPRequestHandler):
    """HTTP request handler for health check endpoints."""
    
    metrics: HealthMetrics = None  # Will be set by the server
    
    def log_message(self, format, *args):
        """Override to use logger instead of stderr."""
        logger.debug(f"Health check: {format % args}")
    
    def do_GET(self):
        """Handle GET requests."""
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        
        if path == "/health":
            self.handle_health()
        elif path == "/ready":
            self.handle_ready()
        elif path == "/metrics":
            self.handle_metrics()
        elif path == "/status":
            self.handle_status()
        else:
            self.send_error(404, "Not Found")
    
    def handle_health(self):
        """Handle liveness probe endpoint."""
        if self.metrics.healthy and self.metrics.state != ApplicationState.SHUTTING_DOWN:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {"status": "healthy", "timestamp": datetime.now().isoformat()}
            self.wfile.write(json.dumps(response).encode())
        else:
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {
                "status": "unhealthy",
                "timestamp": datetime.now().isoformat(),
                "error": self.metrics.error_message or "Service unhealthy"
            }
            self.wfile.write(json.dumps(response).encode())
    
    def handle_ready(self):
        """Handle readiness probe endpoint."""
        if self.metrics.ready and self.metrics.healthy:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {"status": "ready", "timestamp": datetime.now().isoformat()}
            self.wfile.write(json.dumps(response).encode())
        else:
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {
                "status": "not_ready",
                "timestamp": datetime.now().isoformat(),
                "reason": "Service not ready" if not self.metrics.ready else "Service unhealthy"
            }
            self.wfile.write(json.dumps(response).encode())
    
    def handle_metrics(self):
        """Handle Prometheus metrics endpoint."""
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        
        # Generate Prometheus format metrics
        metrics_text = self._generate_prometheus_metrics()
        self.wfile.write(metrics_text.encode())
    
    def handle_status(self):
        """Handle detailed status endpoint."""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        
        status = self.metrics.to_dict()
        status["timestamp"] = datetime.now().isoformat()
        self.wfile.write(json.dumps(status, indent=2).encode())
    
    def _generate_prometheus_metrics(self) -> str:
        """Generate metrics in Prometheus format."""
        lines = []
        
        # Add metric descriptions
        lines.append("# HELP video_cropper_processed_total Total number of processed videos")
        lines.append("# TYPE video_cropper_processed_total counter")
        lines.append(f"video_cropper_processed_total {self.metrics.processed_videos}")
        
        lines.append("# HELP video_cropper_failed_total Total number of failed videos")
        lines.append("# TYPE video_cropper_failed_total counter")
        lines.append(f"video_cropper_failed_total {self.metrics.failed_videos}")
        
        lines.append("# HELP video_cropper_processing_time_seconds Average processing time per video")
        lines.append("# TYPE video_cropper_processing_time_seconds gauge")
        lines.append(f"video_cropper_processing_time_seconds {self.metrics.get_average_processing_time():.3f}")
        
        lines.append("# HELP video_cropper_uptime_seconds Application uptime in seconds")
        lines.append("# TYPE video_cropper_uptime_seconds gauge")
        lines.append(f"video_cropper_uptime_seconds {self.metrics.get_uptime_seconds():.3f}")
        
        lines.append("# HELP video_cropper_ready Application readiness status")
        lines.append("# TYPE video_cropper_ready gauge")
        lines.append(f"video_cropper_ready {1 if self.metrics.ready else 0}")
        
        lines.append("# HELP video_cropper_healthy Application health status")
        lines.append("# TYPE video_cropper_healthy gauge")
        lines.append(f"video_cropper_healthy {1 if self.metrics.healthy else 0}")
        
        # Add state as a labeled metric
        lines.append("# HELP video_cropper_state Application state")
        lines.append("# TYPE video_cropper_state gauge")
        for state in ApplicationState:
            value = 1 if self.metrics.state == state else 0
            lines.append(f'video_cropper_state{{state="{state.value}"}} {value}')
        
        # Add current processing info if available
        if self.metrics.current_video:
            lines.append("# HELP video_cropper_processing Current processing status")
            lines.append("# TYPE video_cropper_processing gauge")
            lines.append(f'video_cropper_processing{{video="{self.metrics.current_video}"}} 1')
        
        return "\n".join(lines) + "\n"


class HealthCheckServer:
    """Health check HTTP server running in a separate thread."""
    
    def __init__(self, port: int = 8080, host: str = "0.0.0.0"):
        """
        Initialize health check server.
        
        Args:
            port: Port to listen on (default: 8080)
            host: Host to bind to (default: 0.0.0.0)
        """
        self.port = port
        self.host = host
        self.metrics = HealthMetrics()
        self.server = None
        self.thread = None
        self.running = False
        
        # Set metrics instance on handler class
        HealthCheckHandler.metrics = self.metrics
    
    def start(self):
        """Start the health check server in a separate thread."""
        if self.running:
            logger.warning("Health check server already running")
            return
        
        self.running = True
        self.thread = threading.Thread(target=self._run_server, daemon=True)
        self.thread.start()
        logger.info(f"Health check server started on {self.host}:{self.port}")
    
    def _run_server(self):
        """Run the HTTP server."""
        try:
            self.server = HTTPServer((self.host, self.port), HealthCheckHandler)
            self.server.timeout = 1.0  # Allow checking self.running periodically
            
            while self.running:
                self.server.handle_request()
        except Exception as e:
            logger.error(f"Health check server error: {e}")
            self.metrics.set_healthy(False, str(e))
        finally:
            if self.server:
                self.server.server_close()
    
    def stop(self):
        """Stop the health check server."""
        if not self.running:
            return
        
        logger.info("Stopping health check server...")
        self.metrics.set_shutting_down()
        self.running = False
        
        if self.thread:
            self.thread.join(timeout=5.0)
        
        logger.info("Health check server stopped")
    
    def set_ready(self, ready: bool = True):
        """Set application readiness state."""
        self.metrics.set_ready(ready)
        logger.debug(f"Application ready state: {ready}")
    
    def set_healthy(self, healthy: bool = True, error_message: Optional[str] = None):
        """Set application health state."""
        self.metrics.set_healthy(healthy, error_message)
        if not healthy:
            logger.warning(f"Application health check failed: {error_message}")
    
    def set_processing(self, video_name: Optional[str] = None):
        """Set current processing video."""
        self.metrics.set_current_video(video_name)
        if video_name:
            logger.debug(f"Processing video: {video_name}")
    
    def record_success(self, processing_time: float = 0.0):
        """Record successful video processing."""
        self.metrics.increment_processed()
        if processing_time > 0:
            self.metrics.add_processing_time(processing_time)
    
    def record_failure(self):
        """Record failed video processing."""
        self.metrics.increment_failed()
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics as dictionary."""
        return self.metrics.to_dict()


# Example usage and testing
if __name__ == "__main__":
    # Configure logging for testing
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    
    # Create and start health check server
    health_server = HealthCheckServer(port=8080)
    health_server.start()
    
    # Simulate application lifecycle
    logger.info("Simulating application lifecycle...")
    
    # Application starting
    time.sleep(2)
    health_server.set_ready(True)
    logger.info("Application ready")
    
    # Simulate processing
    for i in range(3):
        video_name = f"video_{i}.mp4"
        health_server.set_processing(video_name)
        time.sleep(2)
        health_server.record_success(processing_time=1.5 + i * 0.3)
        health_server.set_processing(None)
        logger.info(f"Processed {video_name}")
        time.sleep(1)
    
    # Simulate an error
    health_server.set_processing("video_error.mp4")
    time.sleep(1)
    health_server.record_failure()
    health_server.set_processing(None)
    logger.info("Simulated processing failure")
    
    # Keep server running for testing
    logger.info("Health check server running. Test endpoints:")
    logger.info(f"  http://localhost:8080/health   - Liveness probe")
    logger.info(f"  http://localhost:8080/ready    - Readiness probe")
    logger.info(f"  http://localhost:8080/metrics  - Prometheus metrics")
    logger.info(f"  http://localhost:8080/status   - Detailed status")
    logger.info("Press Ctrl+C to stop...")
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        health_server.stop()
