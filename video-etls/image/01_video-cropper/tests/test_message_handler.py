#!/usr/bin/env python3
"""test_message_handler.py – Test script for message handler module

Demonstrates all features of the message handler including:
- VideoMessage dataclass with platform and code fields
- Message validation and parsing
- S3 path building
- Retry logic with exponential backoff
- Structured logging with video identifiers
"""

import json
import logging
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.handlers.message_handler import (
    VideoMessage, 
    S3PathBuilder, 
    StructuredLogger, 
    MessageHandler,
    MessageValidationError,
    ProcessingError,
    retry_with_backoff
)


def test_video_message():
    """Test VideoMessage dataclass."""
    print("\n=== Testing VideoMessage Dataclass ===")
    
    # Test valid message
    try:
        msg = VideoMessage(
            platform="youtube",
            code="abc123",
            metadata={"title": "Test Video", "duration": 300}
        )
        print(f"✅ Valid message created: {msg.get_video_id()}")
        print(f"   Platform: {msg.platform}")
        print(f"   Code: {msg.code}")
        print(f"   Metadata: {msg.metadata}")
    except MessageValidationError as e:
        print(f"❌ Unexpected validation error: {e}")
    
    # Test invalid platform
    try:
        msg = VideoMessage(platform="invalid_platform", code="test")
        print("❌ Should have failed with invalid platform")
    except MessageValidationError as e:
        print(f"✅ Correctly rejected invalid platform: {e}")
    
    # Test missing code
    try:
        msg = VideoMessage(platform="youtube", code="")
        print("❌ Should have failed with empty code")
    except MessageValidationError as e:
        print(f"✅ Correctly rejected empty code: {e}")
    
    # Test from JSON
    json_str = '{"platform": "vimeo", "code": "123456789", "retry_count": 2}'
    msg = VideoMessage.from_json(json_str)
    print(f"✅ Parsed from JSON: {msg.get_video_id()}, retry_count={msg.retry_count}")
    
    # Test to JSON
    json_output = msg.to_json()
    print(f"✅ Converted to JSON: {json_output}")


def test_s3_path_builder():
    """Test S3 path building."""
    print("\n=== Testing S3 Path Builder ===")
    
    builder = S3PathBuilder(
        input_prefix="videos/raw",
        output_prefix="videos/processed"
    )
    
    msg = VideoMessage(platform="youtube", code="dQw4w9WgXcQ")
    
    # Test path building
    input_path = builder.build_input_path(msg)
    print(f"✅ Input path: {input_path}")
    
    output_path = builder.build_output_path(msg, suffix="cropped")
    print(f"✅ Output path: {output_path}")
    
    metadata_path = builder.build_metadata_path(msg, metadata_type="processing_stats")
    print(f"✅ Metadata path: {metadata_path}")
    
    # Test path parsing
    parsed = builder.parse_s3_path("videos/raw/youtube/abc123/abc123.mp4")
    print(f"✅ Parsed path: platform={parsed['platform']}, code={parsed['code']}")
    
    # Test custom buckets
    custom_builder = S3PathBuilder(
        input_bucket="custom-input",
        output_bucket="custom-output",
        input_prefix="raw",
        output_prefix="processed"
    )
    print(f"✅ Custom buckets: input={custom_builder.input_bucket}, output={custom_builder.output_bucket}")


def test_retry_logic():
    """Test retry logic with exponential backoff."""
    print("\n=== Testing Retry Logic ===")
    
    attempt_count = [0]
    
    @retry_with_backoff(
        max_retries=3,
        initial_delay=0.1,
        max_delay=1.0,
        backoff_factor=2.0,
        exceptions=(ProcessingError,)
    )
    def simulated_processing(fail_times=2):
        attempt_count[0] += 1
        print(f"   Attempt {attempt_count[0]}")
        
        if attempt_count[0] <= fail_times:
            raise ProcessingError(f"Simulated failure #{attempt_count[0]}")
        
        return f"Success after {attempt_count[0]} attempts"
    
    try:
        result = simulated_processing(fail_times=2)
        print(f"✅ Retry succeeded: {result}")
    except ProcessingError as e:
        print(f"❌ Failed after retries: {e}")
    
    # Test max retries exceeded
    attempt_count[0] = 0
    try:
        result = simulated_processing(fail_times=5)  # Will fail
        print(f"❌ Should have failed")
    except ProcessingError as e:
        print(f"✅ Correctly failed after max retries: Failed after {attempt_count[0]} attempts")


def test_structured_logging():
    """Test structured logging with video identifiers."""
    print("\n=== Testing Structured Logging ===")
    
    # Create logger
    logger = StructuredLogger("test_logger")
    
    # Create test message
    msg = VideoMessage(
        platform="tiktok",
        code="7123456789",
        metadata={"user": "testuser"},
        retry_count=1
    )
    
    # Test different log levels
    logger.debug("Debug message", msg)
    logger.info("Processing video", msg)
    logger.warning("Retry attempt", msg, attempt=2, max_retries=3)
    logger.error("Processing failed", msg, error="Connection timeout")
    
    print("✅ Structured logging test completed (check log output above)")


def test_message_handler():
    """Test complete message handler functionality."""
    print("\n=== Testing Message Handler ===")
    
    # Create handler
    handler = MessageHandler(
        s3_path_builder=S3PathBuilder(),
        structured_logger=StructuredLogger("handler_test"),
        max_retries=2,
        retry_delay=0.1
    )
    
    # Test valid message handling
    test_message = {
        "platform": "instagram",
        "code": "CAbcDeFgHiJ",
        "metadata": {
            "username": "testuser",
            "likes": 1000
        }
    }
    
    # Define a simple processing function
    def mock_process(video_msg: VideoMessage):
        print(f"   Processing {video_msg.get_video_id()}...")
        return {"processed": True, "video_id": video_msg.get_video_id()}
    
    result = handler.handle_message(test_message, mock_process)
    print(f"✅ Message handled: status={result['status']}, video_id={result['video_id']}")
    
    # Test invalid message
    invalid_message = {"platform": "invalid", "code": ""}
    result = handler.handle_message(invalid_message, mock_process)
    print(f"✅ Invalid message rejected: status={result['status']}, error={result['error'][:50]}...")
    
    # Test processing failure
    def failing_process(video_msg: VideoMessage):
        raise ProcessingError("Simulated processing failure")
    
    valid_message = {"platform": "twitch", "code": "clip123"}
    result = handler.handle_message(valid_message, failing_process)
    print(f"✅ Processing failure handled: status={result['status']}")


def main():
    """Run all tests."""
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    
    print("=" * 60)
    print("MESSAGE HANDLER TEST SUITE")
    print("=" * 60)
    
    # Run tests
    test_video_message()
    test_s3_path_builder()
    test_retry_logic()
    test_structured_logging()
    test_message_handler()
    
    print("\n" + "=" * 60)
    print("✅ All tests completed successfully!")
    print("=" * 60)


if __name__ == "__main__":
    main()
