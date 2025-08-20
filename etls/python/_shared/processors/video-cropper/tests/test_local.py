#!/usr/bin/env python3
"""Local test script for the video cropper processor."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

# Add the package to Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src import VideoCropper, VideoCropperConfig


def main():
    """Test the video cropper processor locally."""
    parser = argparse.ArgumentParser(description="Test video cropper processor")
    parser.add_argument("--input", type=Path, help="Input video file or directory")
    parser.add_argument(
        "--output", type=Path, help="Output directory (default: tests/output)"
    )
    parser.add_argument(
        "--config", type=Path, help="Config .env file (default: config/.env.sample)"
    )
    parser.add_argument("--cpu", action="store_true", help="Force CPU processing")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")

    args = parser.parse_args()

    # Set up logging
    import logging

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # Determine config file
    config_file = args.config or Path(__file__).parent.parent / "config" / ".env.sample"
    if not config_file.exists():
        print(f"❌ Config file not found: {config_file}")
        return 1

    # Set up output directory
    output_dir = args.output or Path(__file__).parent / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Override for CPU if requested
    if args.cpu:
        os.environ.update(
            {
                "ORN_CROP_HWACCEL": "",
                "ORN_CROP_ENCODER": "libx264",
                "ORN_CROP_PRESET": "medium",
                "ORN_CROP_TUNE": "film",
            }
        )

    # Create config and cropper
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            config = VideoCropperConfig.from_env_file(config_file, Path(tmp_dir))
            cropper = VideoCropper(config)

            print(f"🔧 Configuration: {config}")

            # Check FFmpeg availability
            if not cropper.is_available():
                print("❌ FFmpeg not available. Please install FFmpeg.")
                return 1

            print("✅ FFmpeg is available")

            # Determine input videos
            input_videos = []
            if args.input:
                if args.input.is_file():
                    input_videos = [args.input]
                elif args.input.is_dir():
                    input_videos = list(args.input.glob("**/*.mp4"))
            else:
                # Use test videos
                test_input_dir = Path(__file__).parent / "input"
                for video_dir in test_input_dir.iterdir():
                    if video_dir.is_dir():
                        video_file = video_dir / "video.mp4"
                        if video_file.exists():
                            input_videos.append(video_file)

            if not input_videos:
                print("❌ No input videos found")
                return 1

            print(f"🎬 Found {len(input_videos)} video(s) to process")

            # Process each video
            success_count = 0
            cropped_count = 0
            for i, input_video in enumerate(input_videos, 1):
                video_name = (
                    input_video.parent.name
                    if input_video.parent.name != "input"
                    else input_video.stem
                )

                # Temporary output file (we'll rename based on cropping result)
                temp_output_file = output_dir / f"temp_{video_name}.mp4"

                print(
                    f"\n[{i}/{len(input_videos)}] Processing: {input_video.name} ({video_name})"
                )
                print(f"📁 Input: {input_video}")

                try:
                    result = cropper.crop_video(input_video, temp_output_file)

                    # Determine final filename based on cropping result
                    if result.was_cropped:
                        final_output_file = output_dir / f"cropped_{video_name}.mp4"
                        cropped_count += 1
                        crop_status = "🎯 CROPPED"
                    else:
                        final_output_file = output_dir / f"{video_name}.mp4"
                        crop_status = "📋 COPIED (no cropping needed)"

                    # Rename temp file to final name
                    temp_output_file.rename(final_output_file)

                    print(f"📁 Output: {final_output_file}")

                    # Show file sizes and cropping info
                    input_size = input_video.stat().st_size
                    output_size = final_output_file.stat().st_size
                    size_change = ((output_size - input_size) / input_size) * 100

                    print(f"✅ Success! {crop_status}")
                    if result.crop_rect:
                        w, h, x, y = result.crop_rect
                        print(f"✂️  Crop applied: {w}x{h} at ({x},{y})")
                    print(f"📊 Input size: {input_size:,} bytes")
                    print(f"📊 Output size: {output_size:,} bytes")
                    print(f"📊 Size change: {size_change:+.1f}%")

                    success_count += 1

                except Exception as e:
                    print(f"❌ Error processing {input_video.name}: {e}")
                    # Clean up temp file if it exists
                    if temp_output_file.exists():
                        temp_output_file.unlink()
                    if args.verbose:
                        import traceback

                        traceback.print_exc()

            # Final summary
            print(f"\n🎬 Processing Summary:")
            print(f"📊 Processed: {success_count}/{len(input_videos)} videos")
            print(f"✂️  Cropped: {cropped_count}/{success_count} videos")
            print(
                f"📋 Copied (no cropping needed): {success_count - cropped_count}/{success_count} videos"
            )

            if success_count == len(input_videos):
                print(f"✅ All videos processed successfully!")
            else:
                failed_count = len(input_videos) - success_count
                print(f"❌ {failed_count} video(s) failed to process")

            return 0 if success_count == len(input_videos) else 1

    except Exception as e:
        print(f"❌ Configuration error: {e}")
        if args.verbose:
            import traceback

            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
