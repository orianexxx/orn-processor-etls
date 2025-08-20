"""Parallel video cropper processor with metrics tracking."""

from __future__ import annotations

import json
import logging
import multiprocessing
import platform
import psutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional, Dict, Any

from .config import VideoCropperConfig
from .processor import VideoCropper
from .metrics import MetricsCollector, VideoProcessingMetrics

logger = logging.getLogger(__name__)


@dataclass
class VideoMetrics:
    """Metrics for processing a single video."""

    video_name: str
    input_path: str
    output_path: str
    input_size_bytes: int
    output_size_bytes: int
    was_cropped: bool
    crop_rect: Optional[tuple] = None
    processing_time_seconds: float = 0.0
    detection_time_seconds: float = 0.0
    encoding_time_seconds: float = 0.0
    worker_id: int = 0
    error: Optional[str] = None


@dataclass
class ProcessingReport:
    """Complete processing report with system and performance metrics."""

    # System information
    system_info: Dict[str, Any]

    # Configuration
    config: Dict[str, Any]

    # Processing summary
    total_videos: int
    processed_videos: int
    cropped_videos: int
    failed_videos: int

    # Timing
    total_processing_time_seconds: float
    average_processing_time_seconds: float

    # Resource usage
    max_cpu_workers_used: int
    max_gpu_workers_used: int
    peak_memory_usage_mb: float

    # Individual video metrics
    video_metrics: List[VideoMetrics]

    # Performance stats
    total_input_size_mb: float
    total_output_size_mb: float
    processing_throughput_mbps: float


class ParallelVideoCropper:
    """Parallel video cropper with comprehensive metrics tracking."""

    def __init__(self, config: VideoCropperConfig):
        self.config = config
        self.single_cropper = VideoCropper(config)

        # Determine optimal worker counts
        self.cpu_workers = min(
            self.config.crop_max_cpu_workers, multiprocessing.cpu_count()
        )
        self.gpu_workers = self._detect_gpu_workers()

        logger.info(
            f"Initialized with {self.cpu_workers} CPU workers, {self.gpu_workers} GPU workers"
        )

    def _detect_gpu_workers(self) -> int:
        """Detect available GPU workers based on hardware acceleration."""
        if self.config.crop_max_gpu_workers <= 0:
            return 0

        if not self.config.crop_hwaccel:
            return 0

        try:
            if self.config.crop_hwaccel == "cuda":
                # Check for NVIDIA GPUs
                result = subprocess.run(
                    ["nvidia-smi", "-L"], capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    gpu_count = len(
                        [line for line in result.stdout.split("\n") if "GPU" in line]
                    )
                    return min(self.config.crop_max_gpu_workers, gpu_count)
            elif self.config.crop_hwaccel == "opencl":
                # Basic OpenCL detection (simplified)
                return min(self.config.crop_max_gpu_workers, 1)
        except Exception as e:
            logger.warning(f"GPU detection failed: {e}")

        return 0

    def _get_system_info(self) -> Dict[str, Any]:
        """Collect system information for the report."""
        return {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": multiprocessing.cpu_count(),
            "memory_total_gb": round(psutil.virtual_memory().total / (1024**3), 2),
            "python_version": platform.python_version(),
            "ffmpeg_version": self._get_ffmpeg_version(),
        }

    def _get_ffmpeg_version(self) -> str:
        """Get FFmpeg version."""
        try:
            result = subprocess.run(
                [self.config.crop_ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                first_line = result.stdout.split("\n")[0]
                return (
                    first_line.split(" ")[2]
                    if len(first_line.split(" ")) > 2
                    else "unknown"
                )
        except Exception:
            pass
        return "unknown"

    def _process_single_video(
        self, video_path: Path, output_dir: Path, worker_id: int
    ) -> VideoMetrics:
        """Process a single video and return metrics."""
        video_name = (
            video_path.parent.name
            if video_path.parent.name != "input"
            else video_path.stem
        )
        temp_output = output_dir / f"temp_{worker_id}_{video_name}.mp4"

        start_time = time.time()

        try:
            # Process video
            result = self.single_cropper.crop_video(video_path, temp_output)

            processing_time = time.time() - start_time

            # Determine final output path based on cropping result
            if result.was_cropped:
                final_output = output_dir / f"cropped_{video_name}.mp4"
            else:
                final_output = output_dir / f"{video_name}.mp4"

            # Rename temp file
            temp_output.rename(final_output)

            # Collect metrics
            input_size = video_path.stat().st_size
            output_size = final_output.stat().st_size

            return VideoMetrics(
                video_name=video_name,
                input_path=str(video_path),
                output_path=str(final_output),
                input_size_bytes=input_size,
                output_size_bytes=output_size,
                was_cropped=result.was_cropped,
                crop_rect=result.crop_rect,
                processing_time_seconds=processing_time,
                worker_id=worker_id,
            )

        except Exception as e:
            # Clean up temp file
            if temp_output.exists():
                temp_output.unlink()

            return VideoMetrics(
                video_name=video_name,
                input_path=str(video_path),
                output_path="",
                input_size_bytes=(
                    video_path.stat().st_size if video_path.exists() else 0
                ),
                output_size_bytes=0,
                was_cropped=False,
                processing_time_seconds=time.time() - start_time,
                worker_id=worker_id,
                error=str(e),
            )

    def process_videos(
        self, input_videos: List[Path], output_dir: Path, use_gpu: bool = False
    ) -> ProcessingReport:
        """Process multiple videos in parallel and generate comprehensive report."""

        output_dir.mkdir(parents=True, exist_ok=True)

        # Initialize metrics collector
        metrics_collector = MetricsCollector()
        metrics_collector.start_system_monitoring()

        start_time = time.time()
        system_info = self._get_system_info()

        # Choose executor based on GPU availability and preference
        workers = (
            self.gpu_workers if use_gpu and self.gpu_workers > 0 else self.cpu_workers
        )
        executor_class = ThreadPoolExecutor  # Use threads for I/O bound operations

        logger.info(
            f"Processing {len(input_videos)} videos with {workers} {'GPU' if use_gpu else 'CPU'} workers"
        )

        # Track resource usage
        process = psutil.Process()
        initial_memory = process.memory_info().rss / (1024 * 1024)  # MB
        peak_memory = initial_memory

        video_metrics = []

        with executor_class(max_workers=workers) as executor:
            # Submit all jobs
            future_to_video = {
                executor.submit(
                    self._process_single_video, video, output_dir, i % workers
                ): video
                for i, video in enumerate(input_videos)
            }

            # Process completed jobs
            for future in as_completed(future_to_video):
                video = future_to_video[future]

                try:
                    metrics = future.result()
                    video_metrics.append(metrics)

                    # Convert to metrics format
                    video_processing_metrics = VideoProcessingMetrics(
                        video_name=metrics.video_name,
                        input_path=metrics.input_path,
                        output_path=metrics.output_path,
                        was_cropped=metrics.was_cropped,
                        crop_rect=metrics.crop_rect,
                        total_time_seconds=metrics.processing_time_seconds,
                        detection_time_seconds=metrics.detection_time_seconds,
                        encoding_time_seconds=metrics.encoding_time_seconds,
                        input_size_bytes=metrics.input_size_bytes,
                        output_size_bytes=metrics.output_size_bytes,
                        size_change_percent=(
                            (
                                (metrics.output_size_bytes - metrics.input_size_bytes)
                                / metrics.input_size_bytes
                                * 100
                            )
                            if metrics.input_size_bytes > 0
                            else 0
                        ),
                        compression_ratio=(
                            metrics.output_size_bytes / metrics.input_size_bytes
                            if metrics.input_size_bytes > 0
                            else 1.0
                        ),
                        processing_speed_mbps=(
                            metrics.input_size_bytes
                            / (1024 * 1024)
                            / metrics.processing_time_seconds
                            if metrics.processing_time_seconds > 0
                            else 0
                        ),
                        worker_id=str(metrics.worker_id),
                        error_message=metrics.error,
                        retry_count=0,
                        success=not bool(metrics.error),
                    )

                    metrics_collector.add_video_metrics(video_processing_metrics)

                    # Update peak memory usage
                    current_memory = process.memory_info().rss / (1024 * 1024)
                    peak_memory = max(peak_memory, current_memory)

                    if metrics.error:
                        logger.error(
                            f"Failed to process {metrics.video_name}: {metrics.error}"
                        )
                    else:
                        logger.info(
                            f"Completed {metrics.video_name} in {metrics.processing_time_seconds:.2f}s"
                        )

                except Exception as e:
                    logger.error(f"Unexpected error processing {video}: {e}")

        # Stop system monitoring
        metrics_collector.stop_system_monitoring()

        total_time = time.time() - start_time

        # Calculate statistics
        processed_videos = len([m for m in video_metrics if not m.error])
        cropped_videos = len(
            [m for m in video_metrics if m.was_cropped and not m.error]
        )
        failed_videos = len([m for m in video_metrics if m.error])

        total_input_size = sum(m.input_size_bytes for m in video_metrics) / (
            1024 * 1024
        )  # MB
        total_output_size = sum(m.output_size_bytes for m in video_metrics) / (
            1024 * 1024
        )  # MB

        processing_times = [
            m.processing_time_seconds for m in video_metrics if not m.error
        ]
        avg_processing_time = (
            sum(processing_times) / len(processing_times) if processing_times else 0
        )

        throughput = total_input_size / total_time if total_time > 0 else 0

        # Save metrics
        metrics_path = output_dir / "metrics.json"
        metrics_collector.save_metrics(metrics_path)

        # Generate performance report
        performance_report_path = output_dir / "performance_report.md"
        with open(performance_report_path, "w") as f:
            f.write(metrics_collector.generate_performance_report())

        # Create report
        report = ProcessingReport(
            system_info=system_info,
            config={
                "cpu_workers": self.cpu_workers,
                "gpu_workers": self.gpu_workers,
                "workers_used": workers,
                "use_gpu": use_gpu,
                "hwaccel": self.config.crop_hwaccel,
                "encoder": self.config.crop_encoder,
                "probes": self.config.crop_probes,
                "min_ratio": self.config.crop_min_ratio,
            },
            total_videos=len(input_videos),
            processed_videos=processed_videos,
            cropped_videos=cropped_videos,
            failed_videos=failed_videos,
            total_processing_time_seconds=total_time,
            average_processing_time_seconds=avg_processing_time,
            max_cpu_workers_used=self.cpu_workers if not use_gpu else 0,
            max_gpu_workers_used=self.gpu_workers if use_gpu else 0,
            peak_memory_usage_mb=peak_memory,
            video_metrics=video_metrics,
            total_input_size_mb=total_input_size,
            total_output_size_mb=total_output_size,
            processing_throughput_mbps=throughput,
        )

        return report

    def save_report(self, report: ProcessingReport, report_path: Path) -> None:
        """Save processing report as JSON."""
        report_dict = asdict(report)

        with open(report_path, "w") as f:
            json.dump(report_dict, f, indent=2, default=str)

        logger.info(f"Report saved to {report_path}")
