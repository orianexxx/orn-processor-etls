#!/usr/bin/env python3
"""Test script to verify cropping functionality with a video that has black borders."""

import os
import sys
import subprocess
import tempfile
from pathlib import Path

# Add parent directories to Python path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent.parent))


def create_test_video_with_borders(
    output_path: Path, width: int = 640, height: int = 480, border: int = 50
):
    """Create a test video with black borders using FFmpeg."""
    print(f"Creating test video with {border}px borders: {output_path}")

    # Create a colorful video with black borders
    # Inner content: 540x380, borders: 50px on all sides
    inner_width = width - 2 * border
    inner_height = height - 2 * border

    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={inner_width}x{inner_height}:duration=10:rate=25",
        "-vf",
        f"pad={width}:{height}:{border}:{border}:black",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "23",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Failed to create test video: {result.stderr}")
        return False

    print(f"✅ Created test video: {output_path}")
    return True


def test_cropping():
    """Test the video cropper with our test video."""
    print("🎬 Testing Video Cropping Functionality")
    print("=" * 50)

    # Import after adding to path
    try:
        from config.config import ServiceConfig
        import importlib.util

        # Import VideoCropper using the same method as service.py
        _src_dir = Path(__file__).parent.parent / "src"
        _service_dir = _src_dir.parent
        _acquisition_dir = _service_dir.parent
        _py_dir = _acquisition_dir.parent
        _shared_dir = _py_dir / "_shared"

        def _import_shared_module(module_path: str, name: str):
            spec = importlib.util.spec_from_file_location(
                name, _shared_dir / module_path
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module

        _video_cropper = _import_shared_module(
            "processors/video_cropper.py", "video_cropper"
        )
        VideoCropper = _video_cropper.VideoCropper

    except Exception as e:
        print(f"❌ Failed to import modules: {e}")
        return False

    # Set environment variables for testing
    os.environ.update(
        {
            "TMP_DIR": "/tmp/crop_test",
            "LOG_LEVEL": "DEBUG",
            "RABBITMQ_HOST": "localhost",
            "RABBITMQ_PORT": "5672",
            "RABBITMQ_USERNAME": "test",
            "RABBITMQ_PASSWORD": "test",
            "RABBITMQ_QUEUE_NAME": "test",
            "RABBITMQ_DLQ_EXCHANGE_NAME": "test.dlx",
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_NAME": "test.next",
            "RABBITMQ_NEXT_QUEUE_EXCHANGE_ROUTING_KEY": "test.next",
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_REGION": "us-east-1",
            "S3_INPUT_BUCKET": "test-input",
            "S3_OUTPUT_BUCKET": "test-output",
            # Updated crop parameters matching your working config
            "ORN_CROP_PROBES": "3",
            "ORN_CROP_CLIP_SECS": "2",
            "ORN_CROP_CROPDETECT": "24:16:0",
            "ORN_CROP_SAFE_MARGIN": "4",
            "ORN_MIN_CROP_RATIO": "0.30",
            "ORN_DOWNSCALE": "0.5",
            "ORN_CROP_ENCODER": "libx264",
            "ORN_CROP_PRESET": "medium",
            "ORN_CROP_TUNE": "film",
            "ORN_CROP_CQ": "23",
        }
    )

    try:
        # Create config
        config = ServiceConfig()
        print(f"✅ Config loaded successfully")
        print(f"   - Crop probes: {config.crop_probes}")
        print(f"   - Crop clip secs: {config.crop_clip_secs}")
        print(f"   - Crop min ratio: {config.crop_min_ratio}")
        print(f"   - Crop downscale: {config.crop_downscale}")

        # Create video cropper
        cropper = VideoCropper(config)
        if not cropper.is_available():
            print("❌ FFmpeg not available")
            return False

        print("✅ VideoCropper initialized")

        # Create temporary test video
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)

            # Create test video with 50px black borders
            test_video = temp_path / "test_with_borders.mp4"
            if not create_test_video_with_borders(
                test_video, width=640, height=480, border=50
            ):
                return False

            # Test cropping
            print("\n🎬 Testing crop detection...")
            cropped_video = cropper.crop_video(test_video)

            if cropped_video.exists():
                print(f"✅ Cropped video created: {cropped_video}")

                # Check if the video was actually cropped (not just copied)
                if cropped_video.samefile(test_video):
                    print("⚠️  Video was copied (no crop applied)")
                else:
                    print("🎉 Video was successfully cropped!")

                # Get dimensions of both videos for comparison
                def get_video_dims(video_path):
                    cmd = [
                        "ffprobe",
                        "-v",
                        "error",
                        "-select_streams",
                        "v:0",
                        "-show_entries",
                        "stream=width,height",
                        "-of",
                        "csv=s=x:p=0",
                        str(video_path),
                    ]
                    result = subprocess.run(cmd, capture_output=True, text=True)
                    if result.returncode == 0:
                        return result.stdout.strip()
                    return "unknown"

                orig_dims = get_video_dims(test_video)
                crop_dims = get_video_dims(cropped_video)

                print(f"📏 Original dimensions: {orig_dims}")
                print(f"📏 Cropped dimensions: {crop_dims}")

                if orig_dims != crop_dims:
                    print("🎉 SUCCESS: Video dimensions changed - cropping worked!")
                    return True
                else:
                    print(
                        "❌ FAILED: Video dimensions unchanged - cropping didn't work"
                    )
                    return False
            else:
                print("❌ Cropped video not created")
                return False

    except Exception as e:
        print(f"❌ Test failed with error: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_cropping()
    sys.exit(0 if success else 1)
