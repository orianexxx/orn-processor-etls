#!/usr/bin/env python3
"""GPU parallel video cropper test with comprehensive metrics."""

import os
import sys
import tempfile
from pathlib import Path

# Add the package to Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src import VideoCropperConfig, ParallelVideoCropper


def main():
    """Run GPU parallel processing test."""
    print("🎮 GPU Parallel Video Cropper Test")
    print("==================================")

    try:
        # Setup directories
        test_dir = Path(__file__).parent
        input_dir = test_dir / "input"
        output_dir = test_dir / "output" / "gpu"
        config_file = test_dir.parent / "config" / ".env.sample"

        # Create output directory
        output_dir.mkdir(parents=True, exist_ok=True)

        # Find test videos
        input_videos = list(input_dir.glob("*.mp4"))

        if not input_videos:
            print("❌ No test videos found")
            return 1

        print(f"🎬 Found {len(input_videos)} test videos")

        # Create GPU configuration (using defaults from .env.sample)
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Override environment for GPU processing
            os.environ["ORN_CROP_MAX_CPU_WORKERS"] = "2"  # Fallback CPU workers
            os.environ["ORN_CROP_MAX_GPU_WORKERS"] = "2"  # GPU workers
            # Keep GPU settings from .env.sample

            config = VideoCropperConfig.from_env_file(config_file, Path(tmp_dir))

            print(f"🔧 Configuration:")
            print(f"   CPU Workers: {config.crop_max_cpu_workers}")
            print(f"   GPU Workers: {config.crop_max_gpu_workers}")
            print(f"   Hardware Acceleration: {config.crop_hwaccel or 'None'}")
            print(f"   Encoder: {config.crop_encoder}")
            print(f"   Preset: {config.crop_preset}")

            # Create parallel processor
            processor = ParallelVideoCropper(config)

            # Check if GPU is actually available
            if processor.gpu_workers == 0:
                print("\\n⚠️  No GPU workers available. Reasons could be:")
                print("   - No NVIDIA GPU detected")
                print("   - nvidia-smi not found")
                print("   - CUDA not properly configured")
                print("   - FFmpeg not built with NVENC support")
                print("\\n🖥️  Falling back to CPU-only processing...")
                use_gpu = False
            else:
                print(
                    f"\\n🎮 GPU detected! Using {processor.gpu_workers} GPU worker(s)"
                )
                use_gpu = True

            print(f"\\n🚀 Starting parallel processing...")

            # Process videos
            report = processor.process_videos(
                input_videos=input_videos, output_dir=output_dir, use_gpu=use_gpu
            )

            # Save report
            report_path = output_dir / "metrics.json"
            processor.save_report(report, report_path)

            # Print summary
            processing_type = "GPU" if use_gpu else "CPU (GPU fallback)"
            print(f"\\n📊 {processing_type} Processing Summary:")
            print(f"   Total Videos: {report.total_videos}")
            print(f"   Processed Successfully: {report.processed_videos}")
            print(f"   Videos Cropped: {report.cropped_videos}")
            print(f"   Failed: {report.failed_videos}")
            print(
                f"   Total Processing Time: {report.total_processing_time_seconds:.2f}s"
            )
            print(
                f"   Average Time per Video: {report.average_processing_time_seconds:.2f}s"
            )
            print(f"   Peak Memory Usage: {report.peak_memory_usage_mb:.1f} MB")
            print(
                f"   Processing Throughput: {report.processing_throughput_mbps:.2f} MB/s"
            )
            print(f"   Total Input Size: {report.total_input_size_mb:.1f} MB")
            print(f"   Total Output Size: {report.total_output_size_mb:.1f} MB")

            if use_gpu:
                print(f"   GPU Workers Used: {report.max_gpu_workers_used}")
            else:
                print(f"   CPU Workers Used: {report.max_cpu_workers_used}")

            print(f"\\n📁 Output Files:")
            for video_file in sorted(output_dir.glob("*.mp4")):
                size_mb = video_file.stat().st_size / (1024 * 1024)
                print(f"   {video_file.name} ({size_mb:.2f} MB)")

            print(f"\\n📋 Detailed Metrics: {report_path}")

            # Performance comparison hint
            if not use_gpu:
                print(f"\\n💡 Tip: To enable GPU processing:")
                print(f"   1. Install NVIDIA drivers and CUDA")
                print(f"   2. Ensure FFmpeg is built with NVENC support")
                print(f"   3. Test with: ffmpeg -encoders | grep nvenc")

            # Validate all videos were processed
            if report.processed_videos == report.total_videos:
                print("\\n✅ All videos processed successfully!")
                return 0
            else:
                print(f"\\n⚠️  {report.failed_videos} videos failed to process")
                return 1

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
