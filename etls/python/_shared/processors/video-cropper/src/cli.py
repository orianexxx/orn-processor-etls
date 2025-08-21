#!/usr/bin/env python3
"""Command-line interface for the Video Cropper Processor."""

import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path
from typing import List

# Add the parent directory to Python path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src import VideoCropper, VideoCropperConfig, ParallelVideoCropper


def setup_logging(verbose: bool = False, log_format: str = "plain") -> None:
    """Setup logging configuration."""
    level = logging.DEBUG if verbose else logging.INFO

    if log_format == "json":
        # JSON structured logging
        logging.basicConfig(
            level=level,
            format='{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s"}',
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
    else:
        # Human-readable logging
        logging.basicConfig(
            level=level,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )


def process_single_video(
    input_path: Path,
    output_path: Path,
    config: VideoCropperConfig,
    verbose: bool = False,
) -> dict:
    """Process a single video and return results."""
    logger = logging.getLogger(__name__)

    if verbose:
        logger.info(f"Processing single video: {input_path} -> {output_path}")

    # Create processor
    cropper = VideoCropper(config)

    # Process video
    result = cropper.crop_video(input_path, output_path)

    # Collect metrics
    input_size = input_path.stat().st_size
    output_size = output_path.stat().st_size if output_path.exists() else 0
    size_change = (
        ((output_size - input_size) / input_size) * 100 if input_size > 0 else 0
    )

    return {
        "input_path": str(input_path),
        "output_path": str(output_path),
        "was_cropped": result.was_cropped,
        "crop_rect": result.crop_rect,
        "input_size_bytes": input_size,
        "output_size_bytes": output_size,
        "size_change_percent": round(size_change, 2),
        "success": True,
    }


def process_batch_videos(
    input_paths: List[Path],
    output_dir: Path,
    config: VideoCropperConfig,
    use_gpu: bool = False,
    verbose: bool = False,
) -> dict:
    """Process multiple videos in parallel and return results."""
    logger = logging.getLogger(__name__)

    if verbose:
        logger.info(
            f"Processing {len(input_paths)} videos with {'GPU' if use_gpu else 'CPU'} workers"
        )

    # Create parallel processor
    processor = ParallelVideoCropper(config)

    # Process videos
    report = processor.process_videos(
        input_videos=input_paths, output_dir=output_dir, use_gpu=use_gpu
    )

    # Convert report to dict for JSON output
    return {
        "total_videos": report.total_videos,
        "processed_videos": report.processed_videos,
        "cropped_videos": report.cropped_videos,
        "failed_videos": report.failed_videos,
        "total_processing_time_seconds": round(report.total_processing_time_seconds, 2),
        "average_processing_time_seconds": round(
            report.average_processing_time_seconds, 2
        ),
        "peak_memory_usage_mb": round(report.peak_memory_usage_mb, 2),
        "processing_throughput_mbps": round(report.processing_throughput_mbps, 2),
        "total_input_size_mb": round(report.total_input_size_mb, 2),
        "total_output_size_mb": round(report.total_output_size_mb, 2),
        "cpu_workers_used": report.max_cpu_workers_used,
        "gpu_workers_used": report.max_gpu_workers_used,
        "success": report.processed_videos == report.total_videos,
        "video_metrics": [
            {
                "video_name": vm.video_name,
                "input_path": vm.input_path,
                "output_path": vm.output_path,
                "was_cropped": vm.was_cropped,
                "crop_rect": vm.crop_rect,
                "processing_time_seconds": round(vm.processing_time_seconds, 2),
                "input_size_bytes": vm.input_size_bytes,
                "output_size_bytes": vm.output_size_bytes,
                "error": vm.error,
            }
            for vm in report.video_metrics
        ],
    }


def find_video_files(input_path: Path, recursive: bool = True) -> List[Path]:
    """Find video files in the given path."""
    video_extensions = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}

    if input_path.is_file():
        if input_path.suffix.lower() in video_extensions:
            return [input_path]
        else:
            raise ValueError(f"File {input_path} is not a supported video format")

    elif input_path.is_dir():
        if recursive:
            video_files = []
            for ext in video_extensions:
                video_files.extend(input_path.rglob(f"*{ext}"))
                video_files.extend(input_path.rglob(f"*{ext.upper()}"))
            return sorted(video_files)
        else:
            video_files = []
            for ext in video_extensions:
                video_files.extend(input_path.glob(f"*{ext}"))
                video_files.extend(input_path.glob(f"*{ext.upper()}"))
            return sorted(video_files)

    else:
        raise ValueError(f"Path {input_path} does not exist")


def main() -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Video Cropper Processor - Intelligent video border detection and cropping",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process single video
  video-cropper --input video.mp4 --output cropped.mp4

  # Process single video with CPU workers
  video-cropper --input video.mp4 --output cropped.mp4 --cpu-workers 4

  # Process single video with GPU acceleration
  video-cropper --input video.mp4 --output cropped.mp4 --gpu

  # Batch process all videos in directory
  video-cropper --batch input/ --output output/ --cpu-workers 4

  # Batch process with GPU and save metrics
  video-cropper --batch input/ --output output/ --gpu --save-metrics metrics.json

  # Enhanced metrics with performance report
  video-cropper --batch input/ --output output/ --metrics --performance-report

  # Verbose output with JSON logging
  video-cropper --input video.mp4 --output cropped.mp4 --verbose --log-format json
        """,
    )

    # Input/Output arguments
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--input", "-i", type=Path, help="Input video file")
    input_group.add_argument(
        "--batch",
        "-b",
        type=Path,
        help="Input directory or file pattern for batch processing",
    )

    parser.add_argument(
        "--output", "-o", type=Path, required=True, help="Output file or directory"
    )

    # Processing options
    parser.add_argument(
        "--cpu-workers",
        type=int,
        default=1,
        help="Number of CPU workers for parallel processing (default: 1)",
    )
    parser.add_argument(
        "--gpu-workers",
        type=int,
        default=0,
        help="Number of GPU workers (default: 0, auto-detect if >0)",
    )
    parser.add_argument(
        "--gpu",
        action="store_true",
        help="Use GPU acceleration (equivalent to --gpu-workers 1)",
    )
    parser.add_argument(
        "--encoder",
        choices=["libx264", "h264_nvenc"],
        help="Video encoder to use (default: auto-detect based on GPU availability)",
    )
    parser.add_argument(
        "--quality",
        type=int,
        choices=range(18, 29),
        metavar="[18-28]",
        help="Video quality (lower = higher quality, default: 23)",
    )

    # Configuration options
    parser.add_argument("--config", type=Path, help="Path to .env configuration file")
    parser.add_argument(
        "--probes",
        type=int,
        choices=range(1, 11),
        metavar="[1-10]",
        help="Number of probe points for crop detection (default: 3)",
    )
    parser.add_argument(
        "--min-ratio",
        type=float,
        choices=[x / 100 for x in range(1, 101)],
        metavar="[0.01-1.0]",
        help="Minimum crop ratio threshold (default: 0.10)",
    )

    # Output options
    parser.add_argument(
        "--metrics",
        action="store_true",
        help="Enable detailed metrics collection with system monitoring",
    )
    parser.add_argument(
        "--save-metrics", type=Path, help="Save detailed metrics to JSON file"
    )
    parser.add_argument(
        "--performance-report",
        action="store_true",
        help="Generate detailed performance report in Markdown format",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        default=True,
        help="Recursively search for videos in batch mode (default: True)",
    )
    parser.add_argument(
        "--no-recursive",
        dest="recursive",
        action="store_false",
        help="Don't recursively search for videos in batch mode",
    )

    # Logging options
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose output"
    )
    parser.add_argument(
        "--log-format",
        choices=["plain", "json"],
        default="plain",
        help="Log format (default: plain)",
    )
    parser.add_argument(
        "--quiet", "-q", action="store_true", help="Suppress all output except errors"
    )

    args = parser.parse_args()

    # Setup logging
    if not args.quiet:
        setup_logging(args.verbose, args.log_format)

    logger = logging.getLogger(__name__)

    try:
        # Validate inputs
        if args.input and not args.input.exists():
            logger.error(f"Input file does not exist: {args.input}")
            return 1

        if args.batch and not args.batch.exists():
            logger.error(f"Batch input path does not exist: {args.batch}")
            return 1

        # Setup configuration
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Load config from file if provided
            if args.config:
                config = VideoCropperConfig.from_env_file(args.config, Path(tmp_dir))
            else:
                config = VideoCropperConfig(tmp_dir=Path(tmp_dir))

            # Override config with CLI arguments
            if args.cpu_workers:
                config.crop_max_cpu_workers = args.cpu_workers

            if args.gpu or args.gpu_workers > 0:
                config.crop_max_gpu_workers = (
                    args.gpu_workers if args.gpu_workers > 0 else 1
                )
                if not config.crop_hwaccel:
                    config.crop_hwaccel = "cuda"

            if args.encoder:
                config.crop_encoder = args.encoder

            if args.quality:
                config.crop_cq = args.quality

            if args.probes:
                config.crop_probes = args.probes

            if args.min_ratio:
                config.crop_min_ratio = args.min_ratio

            # Determine processing mode
            if args.input:
                # Single video processing
                if not args.output.suffix:
                    logger.error(
                        "Output must be a file path for single video processing"
                    )
                    return 1

                result = process_single_video(
                    input_path=args.input,
                    output_path=args.output,
                    config=config,
                    verbose=args.verbose,
                )

                # Print results
                if not args.quiet:
                    print(f"✅ Successfully processed: {args.input.name}")
                    print(f"📁 Output: {args.output}")
                    print(f"✂️  Cropped: {result['was_cropped']}")
                    if result["crop_rect"]:
                        w, h, x, y = result["crop_rect"]
                        print(f"📐 Crop applied: {w}x{h} at ({x},{y})")
                    print(f"📊 Size change: {result['size_change_percent']:+.1f}%")

                # Save metrics if requested
                if args.save_metrics:
                    with open(args.save_metrics, "w") as f:
                        json.dump(result, f, indent=2)
                    print(f"📋 Metrics saved to: {args.save_metrics}")

                # Print JSON metrics to stdout if --metrics flag is used
                if args.metrics and not args.save_metrics:
                    print(json.dumps(result, indent=2))
                    sys.stdout.flush()

                return 0 if result["success"] else 1

            else:
                # Batch processing
                if not args.output.is_dir():
                    args.output.mkdir(parents=True, exist_ok=True)

                # Find video files
                try:
                    video_files = find_video_files(args.batch, args.recursive)
                except ValueError as e:
                    logger.error(str(e))
                    return 1

                if not video_files:
                    logger.error(f"No video files found in: {args.batch}")
                    return 1

                if not args.quiet:
                    print(f"🎬 Found {len(video_files)} video(s) to process")

                # Process videos
                use_gpu = args.gpu or args.gpu_workers > 0
                result = process_batch_videos(
                    input_paths=video_files,
                    output_dir=args.output,
                    config=config,
                    use_gpu=use_gpu,
                    verbose=args.verbose,
                )

                # Print summary
                if not args.quiet:
                    print(f"\n📊 Processing Summary:")
                    print(f"   Total Videos: {result['total_videos']}")
                    print(f"   Processed Successfully: {result['processed_videos']}")
                    print(f"   Videos Cropped: {result['cropped_videos']}")
                    print(f"   Failed: {result['failed_videos']}")
                    print(f"   Total Time: {result['total_processing_time_seconds']}s")
                    print(
                        f"   Average Time: {result['average_processing_time_seconds']}s"
                    )
                    print(f"   Peak Memory: {result['peak_memory_usage_mb']} MB")
                    print(f"   Throughput: {result['processing_throughput_mbps']} MB/s")
                    print(f"   CPU Workers: {result['cpu_workers_used']}")
                    print(f"   GPU Workers: {result['gpu_workers_used']}")

                    if result["success"]:
                        print(f"\n✅ All videos processed successfully!")
                    else:
                        print(
                            f"\n⚠️  {result['failed_videos']} video(s) failed to process"
                        )

                # Save metrics if requested
                if args.save_metrics:
                    with open(args.save_metrics, "w") as f:
                        json.dump(result, f, indent=2)
                    if not args.quiet:
                        print(f"📋 Metrics saved to: {args.save_metrics}")

                # Print JSON metrics to stdout if --metrics flag is used
                if args.metrics and not args.save_metrics:
                    print(json.dumps(result, indent=2))
                    sys.stdout.flush()

                return 0 if result["success"] else 1

    except KeyboardInterrupt:
        logger.info("Processing interrupted by user")
        return 130

    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        if args.verbose:
            import traceback

            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
