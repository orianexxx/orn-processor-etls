"""Test the video cropper processor with local test videos."""

import os
import tempfile
from pathlib import Path

import pytest

from src import VideoCropper, VideoCropperConfig, CropResult


class TestVideoCropper:
    """Test video cropper functionality with real video files."""

    @pytest.fixture
    def config(self):
        """Create a test configuration."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Create config with CPU settings for testing
            config = VideoCropperConfig(tmp_dir=Path(tmp_dir))
            # Override for CPU testing (no GPU required)
            config.crop_hwaccel = None
            config.crop_encoder = "libx264"
            config.crop_preset = "medium"
            config.crop_tune = "film"
            yield config

    @pytest.fixture
    def cropper(self, config):
        """Create a video cropper instance."""
        return VideoCropper(config)

    @pytest.fixture
    def test_videos(self):
        """Get list of available test videos."""
        test_dir = Path(__file__).parent / "input"
        video_files = []

        for video_dir in test_dir.iterdir():
            if video_dir.is_dir():
                video_file = video_dir / "video.mp4"
                if video_file.exists():
                    video_files.append(video_file)

        return video_files

    def test_ffmpeg_available(self, cropper):
        """Test that FFmpeg is available."""
        assert cropper.is_available(), "FFmpeg is not available in PATH"

    def test_config_validation(self):
        """Test configuration validation."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Valid config should work
            config = VideoCropperConfig(tmp_dir=Path(tmp_dir))
            assert config.crop_probes > 0
            assert config.crop_clip_secs > 0

            # Invalid config should raise error
            with pytest.raises(ValueError, match="tmp_dir is required"):
                VideoCropperConfig(tmp_dir=None)

    def test_crop_video_basic(self, cropper, test_videos, config):
        """Test basic video cropping functionality."""
        if not test_videos:
            pytest.skip("No test videos available")

        # Test with first available video
        test_video = test_videos[0]
        output_dir = Path(__file__).parent / "output"
        output_dir.mkdir(exist_ok=True)

        output_file = output_dir / f"cropped_{test_video.parent.name}.mp4"

        # Process the video
        result = cropper.crop_video(test_video, output_file)

        # Verify result is CropResult object
        assert isinstance(result, CropResult), "Expected CropResult object"

        # Verify output file exists
        assert (
            result.output_path.exists()
        ), f"Output file not created: {result.output_path}"
        assert result.output_path.stat().st_size > 0, "Output file is empty"

        print(f"✅ Successfully processed: {test_video.parent.name}")
        print(f"📁 Output: {result.output_path}")
        if result.was_cropped:
            print(f"✂️  Video was cropped")
        else:
            print(f"📋 Video was copied (no cropping needed)")

    def test_crop_multiple_videos(self, cropper, test_videos, config):
        """Test cropping multiple videos."""
        if len(test_videos) < 2:
            pytest.skip("Need at least 2 test videos")

        output_dir = Path(__file__).parent / "output"
        output_dir.mkdir(exist_ok=True)

        processed_count = 0
        max_videos = min(3, len(test_videos))  # Test up to 3 videos

        for test_video in test_videos[:max_videos]:
            output_file = output_dir / f"cropped_{test_video.parent.name}.mp4"

            try:
                result = cropper.crop_video(test_video, output_file)
                assert isinstance(result, CropResult), "Expected CropResult object"
                assert result.output_path.exists()
                processed_count += 1
                print(f"✅ Processed: {test_video.parent.name}")
            except Exception as e:
                print(f"❌ Failed to process {test_video.parent.name}: {e}")

        assert processed_count > 0, "No videos were successfully processed"
        print(f"🎬 Successfully processed {processed_count}/{max_videos} videos")

    def test_config_from_env_file(self, test_videos):
        """Test loading configuration from .env file."""
        config_dir = Path(__file__).parent.parent / "config"
        env_sample = config_dir / ".env.sample"

        if not env_sample.exists():
            pytest.skip(".env.sample file not found")

        # Clear any existing environment variables that might override
        original_env = {}
        override_vars = [
            "ORN_CROP_ENCODER",
            "ORN_CROP_HWACCEL",
            "ORN_CROP_PRESET",
            "ORN_CROP_TUNE",
        ]
        for var in override_vars:
            if var in os.environ:
                original_env[var] = os.environ[var]
                del os.environ[var]

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                config = VideoCropperConfig.from_env_file(env_sample, Path(tmp_dir))

                # Verify config loaded properly from .env.sample
                assert config.crop_probes == 3
                assert config.crop_clip_secs == 2
                assert (
                    config.crop_encoder == "h264_nvenc"
                )  # From .env.sample, not overridden

                print("✅ Configuration loaded from .env.sample")
        finally:
            # Restore original environment variables
            for var, value in original_env.items():
                os.environ[var] = value


if __name__ == "__main__":
    """Run tests directly for quick testing."""
    import sys

    # Add the package to Python path
    sys.path.insert(0, str(Path(__file__).parent.parent))

    # Set environment for CPU testing
    os.environ.update(
        {
            "ORN_CROP_HWACCEL": "",  # Force CPU
            "ORN_CROP_ENCODER": "libx264",
            "ORN_CROP_PRESET": "medium",
            "ORN_CROP_TUNE": "film",
        }
    )

    # Run basic test
    with tempfile.TemporaryDirectory() as tmp_dir:
        config = VideoCropperConfig(tmp_dir=Path(tmp_dir))
        cropper = VideoCropper(config)

        # Check FFmpeg availability
        if not cropper.is_available():
            print("❌ FFmpeg not available. Please install FFmpeg.")
            sys.exit(1)

        # Find test videos
        test_dir = Path(__file__).parent / "input"
        test_videos = []
        for video_dir in test_dir.iterdir():
            if video_dir.is_dir():
                video_file = video_dir / "video.mp4"
                if video_file.exists():
                    test_videos.append(video_file)

        if not test_videos:
            print("❌ No test videos found in tests/input/")
            sys.exit(1)

        print(f"🎬 Found {len(test_videos)} test videos")

        # Test first video
        output_dir = Path(__file__).parent / "output"
        output_dir.mkdir(exist_ok=True)

        test_video = test_videos[0]
        output_file = output_dir / f"cropped_{test_video.parent.name}.mp4"

        print(f"🎬 Processing: {test_video.parent.name}")
        try:
            result = cropper.crop_video(test_video, output_file)
            print(f"✅ Success! Output: {result.output_path}")
            print(f"📊 Input size: {test_video.stat().st_size:,} bytes")
            print(f"📊 Output size: {result.output_path.stat().st_size:,} bytes")
            if result.was_cropped:
                print(f"✂️  Video was cropped (crop_rect: {result.crop_rect})")
            else:
                print(f"📋 Video was copied (no cropping needed)")
        except Exception as e:
            print(f"❌ Error: {e}")
            sys.exit(1)
