#!/usr/bin/env python3
"""peek_messages.py – Peek at messages in RabbitMQ queue

Shows messages currently in the queue without consuming them.
"""

import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Add parent directory to path to import the client
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from utils.py.clients.rabbitmq_client import RabbitMQClient


def main():
    """Main function to peek at messages."""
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
    
    print("Connected to RabbitMQ successfully\n")
    
    # Get queue message count
    if client.channel:
        method = client.channel.queue_declare(queue=rabbitmq_queue, passive=True)
        message_count = method.method.message_count
        print(f"Messages in queue: {message_count}")
        
        if message_count > 0:
            print(f"\nPeeking at first message (without consuming):")
            print("=" * 50)
            
            # Peek at one message without acknowledgment
            method, properties, body = client.channel.basic_get(
                queue=rabbitmq_queue,
                auto_ack=False
            )
            
            if method:
                # Parse and display the message
                message = json.loads(body.decode('utf-8'))
                print(json.dumps(message, indent=2))
                
                # Return the message to the queue (nack with requeue)
                client.channel.basic_nack(
                    delivery_tag=method.delivery_tag,
                    requeue=True
                )
                print("=" * 50)
                print("Message returned to queue (not consumed)")
        else:
            print("Queue is empty")
    
    # Close connection
    client.close()


if __name__ == "__main__":
    main()
