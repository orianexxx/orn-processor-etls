"""Enhanced metrics and performance analysis for the Video Cropper Processor."""

import json
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import psutil
import platform
import subprocess
import threading


@dataclass
class SystemMetrics:
    """System performance metrics during processing."""

    timestamp: str
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_available_mb: float
    disk_io_read_mb: float
    disk_io_write_mb: float


@dataclass
class VideoProcessingMetrics:
    """Detailed metrics for a single video processing operation."""

    video_name: str
    input_path: str
    output_path: str
    was_cropped: bool
    crop_rect: Optional[tuple]

    # Timing metrics
    total_time_seconds: float
    detection_time_seconds: float
    encoding_time_seconds: float

    # Size metrics
    input_size_bytes: int
    output_size_bytes: int
    size_change_percent: float
    compression_ratio: float

    # Performance metrics
    processing_speed_mbps: float
    worker_id: Optional[str]

    # Error tracking
    error_message: Optional[str]
    retry_count: int
    success: bool


@dataclass
class BatchProcessingMetrics:
    """Comprehensive metrics for batch processing operations."""

    # Batch information
    batch_id: str
    start_time: str
    end_time: str
    total_duration_seconds: float

    # Video statistics
    total_videos: int
    processed_videos: int
    cropped_videos: int
    failed_videos: int

    # Performance statistics
    average_processing_time_seconds: float
    median_processing_time_seconds: float
    fastest_video_time_seconds: float
    slowest_video_time_seconds: float

    # Throughput metrics
    total_input_size_mb: float
    total_output_size_mb: float
    average_throughput_mbps: float
    peak_throughput_mbps: float

    # Resource utilization
    peak_cpu_percent: float
    peak_memory_mb: float
    average_cpu_percent: float
    average_memory_mb: float

    # Worker utilization
    cpu_workers_used: int
    gpu_workers_used: int

    # Quality metrics
    average_compression_ratio: float

    # Error analysis
    error_summary: Dict[str, int]
    retry_summary: Dict[str, int]

    # Individual video metrics
    video_metrics: List[VideoProcessingMetrics]

    # System metrics over time
    system_metrics: List[SystemMetrics]


class MetricsCollector:
    """Metrics collection and analysis system."""

    def __init__(self, batch_id: Optional[str] = None):
        self.batch_id = batch_id or f"batch_{int(time.time())}"
        self.start_time = datetime.now()
        self.system_metrics: List[SystemMetrics] = []
        self.video_metrics: List[VideoProcessingMetrics] = []
        self.monitoring_thread: Optional[threading.Thread] = None
        self.stop_monitoring = threading.Event()

        # Performance tracking
        self.peak_cpu = 0.0
        self.peak_memory = 0.0
        self.total_cpu_samples = 0
        self.total_memory_samples = 0
        self.cpu_sum = 0.0
        self.memory_sum = 0.0

        # Throughput tracking
        self.throughput_samples: List[float] = []

    def start_system_monitoring(self, interval_seconds: float = 1.0):
        """Start background system metrics collection."""
        self.monitoring_thread = threading.Thread(
            target=self._monitor_system, args=(interval_seconds,), daemon=True
        )
        self.monitoring_thread.start()

    def stop_system_monitoring(self):
        """Stop system metrics collection."""
        self.stop_monitoring.set()
        if self.monitoring_thread:
            self.monitoring_thread.join(timeout=5.0)

    def _monitor_system(self, interval_seconds: float):
        """Background system monitoring thread."""
        disk_io = psutil.disk_io_counters()

        while not self.stop_monitoring.wait(interval_seconds):
            try:
                # CPU and Memory
                cpu_percent = psutil.cpu_percent(interval=0.1)
                memory = psutil.virtual_memory()

                # Update peak values
                self.peak_cpu = max(self.peak_cpu, cpu_percent)
                self.peak_memory = max(self.peak_memory, memory.percent)

                # Update averages
                self.cpu_sum += cpu_percent
                self.memory_sum += memory.percent
                self.total_cpu_samples += 1
                self.total_memory_samples += 1

                # Disk I/O
                current_disk_io = psutil.disk_io_counters()
                disk_read_mb = (current_disk_io.read_bytes - disk_io.read_bytes) / (
                    1024 * 1024
                )
                disk_write_mb = (current_disk_io.write_bytes - disk_io.write_bytes) / (
                    1024 * 1024
                )
                disk_io = current_disk_io

                # Create metrics
                metrics = SystemMetrics(
                    timestamp=datetime.now().isoformat(),
                    cpu_percent=cpu_percent,
                    memory_percent=memory.percent,
                    memory_used_mb=memory.used / (1024 * 1024),
                    memory_available_mb=memory.available / (1024 * 1024),
                    disk_io_read_mb=disk_read_mb,
                    disk_io_write_mb=disk_write_mb,
                )

                self.system_metrics.append(metrics)

            except Exception:
                # Continue monitoring even if there's an error
                continue

    def add_video_metrics(self, metrics: VideoProcessingMetrics):
        """Add metrics for a single video processing operation."""
        self.video_metrics.append(metrics)

        # Track throughput
        if metrics.processing_speed_mbps > 0:
            self.throughput_samples.append(metrics.processing_speed_mbps)

    def get_system_info(self) -> Dict[str, Any]:
        """Get comprehensive system information."""
        try:
            # CPU info
            cpu_count = psutil.cpu_count()
            cpu_freq = psutil.cpu_freq()

            # Memory info
            memory = psutil.virtual_memory()

            # Disk info
            disk = psutil.disk_usage("/")

            # GPU info (if available)
            gpu_info = self._get_gpu_info()

            return {
                "platform": platform.platform(),
                "python_version": platform.python_version(),
                "cpu_count": cpu_count,
                "cpu_frequency_mhz": cpu_freq.current if cpu_freq else None,
                "memory_total_gb": memory.total / (1024**3),
                "memory_available_gb": memory.available / (1024**3),
                "disk_total_gb": disk.total / (1024**3),
                "disk_free_gb": disk.free / (1024**3),
                "gpu_info": gpu_info,
            }
        except Exception as e:
            return {"error": str(e)}

    def _get_gpu_info(self) -> Optional[Dict[str, Any]]:
        """Get GPU information if available."""
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                gpus = []
                for line in lines:
                    if line.strip():
                        parts = line.split(", ")
                        if len(parts) >= 3:
                            gpus.append(
                                {
                                    "name": parts[0],
                                    "memory_total_mb": int(parts[1]),
                                    "memory_free_mb": int(parts[2]),
                                }
                            )
                return {"gpus": gpus, "count": len(gpus)}
        except Exception:
            pass
        return None

    def generate_batch_metrics(self) -> BatchProcessingMetrics:
        """Generate comprehensive batch processing metrics."""
        end_time = datetime.now()
        total_duration = (end_time - self.start_time).total_seconds()

        # Calculate statistics
        processing_times = [
            vm.total_time_seconds for vm in self.video_metrics if vm.success
        ]
        compression_ratios = [
            vm.compression_ratio for vm in self.video_metrics if vm.success
        ]

        # Error analysis
        error_summary = {}
        retry_summary = {}
        for vm in self.video_metrics:
            if vm.error_message:
                error_summary[vm.error_message] = (
                    error_summary.get(vm.error_message, 0) + 1
                )
            if vm.retry_count > 0:
                retry_summary[str(vm.retry_count)] = (
                    retry_summary.get(str(vm.retry_count), 0) + 1
                )

        # Calculate averages
        avg_cpu = (
            self.cpu_sum / self.total_cpu_samples if self.total_cpu_samples > 0 else 0
        )
        avg_memory = (
            self.memory_sum / self.total_memory_samples
            if self.total_memory_samples > 0
            else 0
        )

        return BatchProcessingMetrics(
            batch_id=self.batch_id,
            start_time=self.start_time.isoformat(),
            end_time=end_time.isoformat(),
            total_duration_seconds=total_duration,
            total_videos=len(self.video_metrics),
            processed_videos=len([vm for vm in self.video_metrics if vm.success]),
            cropped_videos=len([vm for vm in self.video_metrics if vm.was_cropped]),
            failed_videos=len([vm for vm in self.video_metrics if not vm.success]),
            average_processing_time_seconds=(
                sum(processing_times) / len(processing_times) if processing_times else 0
            ),
            median_processing_time_seconds=(
                sorted(processing_times)[len(processing_times) // 2]
                if processing_times
                else 0
            ),
            fastest_video_time_seconds=min(processing_times) if processing_times else 0,
            slowest_video_time_seconds=max(processing_times) if processing_times else 0,
            total_input_size_mb=sum(vm.input_size_bytes for vm in self.video_metrics)
            / (1024 * 1024),
            total_output_size_mb=sum(vm.output_size_bytes for vm in self.video_metrics)
            / (1024 * 1024),
            average_throughput_mbps=(
                sum(self.throughput_samples) / len(self.throughput_samples)
                if self.throughput_samples
                else 0
            ),
            peak_throughput_mbps=(
                max(self.throughput_samples) if self.throughput_samples else 0
            ),
            peak_cpu_percent=self.peak_cpu,
            peak_memory_mb=self.peak_memory,
            average_cpu_percent=avg_cpu,
            average_memory_mb=avg_memory,
            cpu_workers_used=1,
            gpu_workers_used=0,
            average_compression_ratio=(
                sum(compression_ratios) / len(compression_ratios)
                if compression_ratios
                else 0
            ),
            error_summary=error_summary,
            retry_summary=retry_summary,
            video_metrics=self.video_metrics,
            system_metrics=self.system_metrics,
        )

    def save_metrics(self, output_path: Path, format: str = "json"):
        """Save metrics to file."""
        batch_metrics = self.generate_batch_metrics()

        if format.lower() == "json":
            # Convert to dict and save as JSON
            metrics_dict = asdict(batch_metrics)
            metrics_dict["system_info"] = self.get_system_info()

            with open(output_path, "w") as f:
                json.dump(metrics_dict, f, indent=2, default=str)

        elif format.lower() == "csv":
            # Save as CSV
            import csv

            with open(output_path, "w", newline="") as f:
                writer = csv.writer(f)
                # Write header
                writer.writerow(
                    [
                        "video_name",
                        "was_cropped",
                        "total_time_seconds",
                        "input_size_mb",
                        "output_size_mb",
                        "compression_ratio",
                        "processing_speed_mbps",
                        "success",
                    ]
                )
                # Write data
                for vm in batch_metrics.video_metrics:
                    writer.writerow(
                        [
                            vm.video_name,
                            vm.was_cropped,
                            vm.total_time_seconds,
                            vm.input_size_bytes / (1024 * 1024),
                            vm.output_size_bytes / (1024 * 1024),
                            vm.compression_ratio,
                            vm.processing_speed_mbps,
                            vm.success,
                        ]
                    )

    def generate_performance_report(self) -> str:
        """Generate a human-readable performance report."""
        batch_metrics = self.generate_batch_metrics()

        report = f"""
            # Video Cropper Performance Report

            ## Batch Information
            - **Batch ID**: {batch_metrics.batch_id}
            - **Start Time**: {batch_metrics.start_time}
            - **End Time**: {batch_metrics.end_time}
            - **Total Duration**: {batch_metrics.total_duration_seconds:.2f} seconds

            ## Processing Summary
            - **Total Videos**: {batch_metrics.total_videos}
            - **Successfully Processed**: {batch_metrics.processed_videos}
            - **Videos Cropped**: {batch_metrics.cropped_videos}
            - **Failed Videos**: {batch_metrics.failed_videos}
            - **Success Rate**: {(batch_metrics.processed_videos / batch_metrics.total_videos * 100):.1f}%

            ## Performance Metrics
            - **Average Processing Time**: {batch_metrics.average_processing_time_seconds:.2f} seconds
            - **Fastest Video**: {batch_metrics.fastest_video_time_seconds:.2f} seconds
            - **Slowest Video**: {batch_metrics.slowest_video_time_seconds:.2f} seconds
            - **Average Throughput**: {batch_metrics.average_throughput_mbps:.2f} MB/s
            - **Peak Throughput**: {batch_metrics.peak_throughput_mbps:.2f} MB/s

            ## Resource Utilization
            - **Peak CPU Usage**: {batch_metrics.peak_cpu_percent:.1f}%
            - **Average CPU Usage**: {batch_metrics.average_cpu_percent:.1f}%
            - **Peak Memory Usage**: {batch_metrics.peak_memory_mb:.1f} MB
            - **Average Memory Usage**: {batch_metrics.average_memory_mb:.1f} MB

            ## Quality Metrics
            - **Average Compression Ratio**: {batch_metrics.average_compression_ratio:.2f}
            - **Total Input Size**: {batch_metrics.total_input_size_mb:.1f} MB
            - **Total Output Size**: {batch_metrics.total_output_size_mb:.1f} MB

            ## Error Analysis
        """

        if batch_metrics.error_summary:
            report += "\n### Errors Encountered:\n"
            for error, count in batch_metrics.error_summary.items():
                report += f"- **{error}**: {count} occurrences\n"
        else:
            report += "\n### No errors encountered during processing.\n"

        if batch_metrics.retry_summary:
            report += "\n### Retry Summary:\n"
            for retries, count in batch_metrics.retry_summary.items():
                report += f"- **{retries} retries**: {count} videos\n"

        return report
