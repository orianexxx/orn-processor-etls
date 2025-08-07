#!/usr/bin/env python3
"""Standalone test script for S3 path validation and sanitization."""

import re
from typing import Tuple

# Copy the validation logic from main.py for testing
VALID_PLATFORMS = {"youtube", "vimeo", "instagram", "tiktok", "facebook", "twitter", "custom"}
CODE_PATTERN = re.compile(r'^[a-zA-Z0-9_-]+$')
MAX_CODE_LENGTH = 100


def sanitize_s3_key_component(component: str) -> str:
    """Sanitize S3 key component to prevent path traversal."""
    if '..' in component or '/' in component or '\\' in component:
        raise ValueError(f"Invalid S3 key component: contains path traversal characters")
    
    component = component.strip()
    if not component:
        raise ValueError("S3 key component cannot be empty")
    
    return component


def validate_platform_code(platform: str, code: str) -> Tuple[str, str]:
    """Validate and sanitize platform and code values."""
    platform = platform.lower().strip()
    if platform not in VALID_PLATFORMS:
        raise ValueError(f"Invalid platform: {platform}. Must be one of: {', '.join(VALID_PLATFORMS)}")
    
    code = code.strip()
    if not code:
        raise ValueError("Code cannot be empty")
    
    if len(code) > MAX_CODE_LENGTH:
        raise ValueError(f"Code too long: {len(code)} characters (max: {MAX_CODE_LENGTH})")
    
    if not CODE_PATTERN.match(code):
        raise ValueError(f"Invalid code format: {code}. Must contain only alphanumeric characters, underscores, and hyphens")
    
    sanitized_platform = sanitize_s3_key_component(platform)
    sanitized_code = sanitize_s3_key_component(code)
    
    return sanitized_platform, sanitized_code


def parse_s3_input_path(s3_key: str) -> Tuple[str, str]:
    """Parse S3 input path to extract platform and code."""
    s3_key = s3_key.strip('/')
    parts = s3_key.split('/')
    
    if len(parts) < 3:
        raise ValueError(f"Invalid S3 input path format: {s3_key}. Expected: <platform>/<code>/video.mp4")
    
    platform = parts[0]
    code = parts[1]
    
    return validate_platform_code(platform, code)


def build_s3_output_path(platform: str, code: str, filename: str = "video.mp4") -> str:
    """Build S3 output path with validated components."""
    platform, code = validate_platform_code(platform, code)
    filename = sanitize_s3_key_component(filename)
    return f"{platform}/{code}/{filename}"


def test_scenarios():
    """Test various S3 path scenarios."""
    print("=" * 60)
    print("S3 PATH VALIDATION TESTS")
    print("=" * 60)
    
    # Test valid input paths
    print("\n✅ Valid Input Paths:")
    valid_paths = [
        "youtube/dQw4w9WgXcQ/video.mp4",
        "instagram/reel_123456/video.mp4",
        "tiktok/user-video-123/video.mp4",
        "vimeo/12345678/video.mp4",
        "custom/my_custom_video/video.mp4",
    ]
    
    for path in valid_paths:
        try:
            platform, code = parse_s3_input_path(path)
            output = build_s3_output_path(platform, code)
            print(f"  ✓ {path}")
            print(f"    → Platform: {platform}, Code: {code}")
            print(f"    → Output: {output}")
        except Exception as e:
            print(f"  ✗ {path}: {e}")
    
    # Test invalid input paths
    print("\n❌ Invalid Input Paths (should fail):")
    invalid_paths = [
        ("../parent/code/video.mp4", "Path traversal attempt"),
        ("youtube/../video.mp4", "Path traversal in platform"),
        ("invalid_platform/code/video.mp4", "Invalid platform"),
        ("youtube/invalid@code/video.mp4", "Invalid code characters"),
        ("youtube//video.mp4", "Empty code"),
        ("video.mp4", "Missing structure"),
    ]
    
    for path, reason in invalid_paths:
        try:
            platform, code = parse_s3_input_path(path)
            print(f"  ✗ {path} - Should have failed! ({reason})")
        except ValueError as e:
            print(f"  ✓ {path} - Correctly rejected: {reason}")
    
    # Test path sanitization
    print("\n🔒 Path Sanitization Tests:")
    sanitization_tests = [
        ("youtube", "abc123", "video.mp4", True),
        ("youtube", "../parent", "video.mp4", False),
        ("youtube", "abc123", "../video.mp4", False),
        ("youtube", "code/with/slash", "video.mp4", False),
        ("youtube", "code\\with\\backslash", "video.mp4", False),
    ]
    
    for platform, code, filename, should_pass in sanitization_tests:
        try:
            output = build_s3_output_path(platform, code, filename)
            if should_pass:
                print(f"  ✓ ({platform}, {code}, {filename}) → {output}")
            else:
                print(f"  ✗ ({platform}, {code}, {filename}) - Should have been rejected!")
        except ValueError:
            if not should_pass:
                print(f"  ✓ ({platform}, {code}, {filename}) - Correctly rejected")
            else:
                print(f"  ✗ ({platform}, {code}, {filename}) - Should have passed!")
    
    # Test message structure
    print("\n📦 Example Message Processing:")
    messages = [
        {
            "description": "Standard message with S3 path",
            "input_s3_key": "youtube/dQw4w9WgXcQ/video.mp4",
            "platform": None,
            "code": None,
        },
        {
            "description": "Message with platform/code override",
            "input_s3_key": "some/random/path.mp4",
            "platform": "instagram",
            "code": "reel_override",
        },
    ]
    
    for msg in messages:
        print(f"\n  {msg['description']}:")
        print(f"    Input S3 key: {msg['input_s3_key']}")
        
        if msg['platform'] and msg['code']:
            print(f"    Override: platform={msg['platform']}, code={msg['code']}")
            try:
                platform, code = validate_platform_code(msg['platform'], msg['code'])
                output = build_s3_output_path(platform, code)
                print(f"    Output: oriane-crops/{output}")
            except ValueError as e:
                print(f"    Error: {e}")
        else:
            try:
                platform, code = parse_s3_input_path(msg['input_s3_key'])
                output = build_s3_output_path(platform, code)
                print(f"    Parsed: platform={platform}, code={code}")
                print(f"    Output: oriane-crops/{output}")
            except ValueError as e:
                print(f"    Error: {e}")
    
    print("\n" + "=" * 60)
    print("TESTS COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    test_scenarios()
