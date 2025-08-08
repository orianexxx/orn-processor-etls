#!/usr/bin/env python3
"""send_test_messages.py – Send test messages to RabbitMQ

Loads test messages from tests/test_messages.json and sends them
to the video-processing-queue with the correct format expected by the service.
"""

import json
import os
import sys
from pathlib import Path
from typing import Dict, Any, List
from dotenv import load_dotenv

# Add parent directory to path to import the client
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from utils.py.clients.rabbitmq_client import RabbitMQClient


def load_test_messages(file_path: str) -> List[Dict[str, Any]]:
    """Load test messages from JSON file.
    
    Args:
        file_path: Path to JSON file with test messages
        
    Returns:
        List of test message dictionaries
    """
    with open(file_path, 'r') as f:
        return json.load(f)


def transform_message(test_msg: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Transform test message to the format expected by the service.
    
    Args:
        test_msg: Test message with platform and code
        index: Message index for video_id generation
        
    Returns:
        Transformed message for the queue
    """
    platform = test_msg.get("platform", "instagram")
    code = test_msg.get("code", f"test-{index:03d}")
    
    # Build the S3 input key based on the expected format: <platform>/<code>/video.mp4
    input_s3_key = f"{platform}/{code}/video.mp4"
    
    # Build the message in the format expected by the service
    message = {
        "video_id": f"test-video-{index:03d}",
        "input_s3_key": input_s3_key,
        "job_id": f"test-job-{index:03d}",
        "platform": platform,
        "code": code
    }
    
    return message


def main():
    """Main function to send test messages."""
    # Load environment variables
    env_path = Path(__file__).parent.parent.parent / '.env'
    if env_path.exists():
        load_dotenv(env_path)
        print(f"Loaded environment from {env_path}")
    
    # Get RabbitMQ configuration from environment
    rabbitmq_host = os.getenv('RABBITMQ_HOST', 'localhost')
    rabbitmq_port = int(os.getenv('RABBITMQ_PORT', '5672'))
    rabbitmq_user = os.getenv('RABBITMQ_USER', 'guest')
    rabbitmq_password = os.getenv('RABBITMQ_PASSWORD', 'guest')
    rabbitmq_queue = os.getenv('RABBITMQ_QUEUE', 'video-processing-queue')
    
    print(f"Connecting to RabbitMQ at {rabbitmq_host}:{rabbitmq_port}")
    print(f"Queue: {rabbitmq_queue}")
    
    # Initialize RabbitMQ client
    client = RabbitMQClient(
        host=rabbitmq_host,
        port=rabbitmq_port,
        username=rabbitmq_user,
        password=rabbitmq_password,
        queue_name=rabbitmq_queue,
        enable_dlq=False  # Disabled to match existing queue configuration
    )
    
    # Connect to RabbitMQ
    if not client.connect():
        print("Failed to connect to RabbitMQ")
        sys.exit(1)
    
    print("Connected to RabbitMQ successfully")
    
    # Load test messages
    test_messages_path = Path(__file__).parent.parent.parent / 'tests' / 'test_messages.json'
    if not test_messages_path.exists():
        print(f"Test messages file not found: {test_messages_path}")
        sys.exit(1)
    
    test_messages = load_test_messages(str(test_messages_path))
    print(f"Loaded {len(test_messages)} test messages from {test_messages_path}")
    
    # Send each test message
    success_count = 0
    failed_count = 0
    
    for i, test_msg in enumerate(test_messages, 1):
        # Transform message to expected format
        message = transform_message(test_msg, i)
        
        print(f"\nSending message {i}/{len(test_messages)}:")
        print(f"  video_id: {message['video_id']}")
        print(f"  input_s3_key: {message['input_s3_key']}")
        print(f"  job_id: {message['job_id']}")
        
        # Send message
        if client.send_message(message):
            print(f"  ✓ Message sent successfully")
            success_count += 1
        else:
            print(f"  ✗ Failed to send message")
            failed_count += 1
    
    # Close connection
    client.close()
    
    # Summary
    print(f"\n{'='*50}")
    print(f"Summary:")
    print(f"  Total messages: {len(test_messages)}")
    print(f"  Successfully sent: {success_count}")
    print(f"  Failed: {failed_count}")
    print(f"{'='*50}")
    
    if failed_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
