"""kubemq_client.py – Message queue client wrapper

Provides a KubeMQ-style interface wrapping the RabbitMQ client
to hide implementation details and simplify testing.

This module wraps the RabbitMQ client with a simpler interface:
  • pull(queue_name) -> message or None (single message)
  • ack(message)
  • reject(message)
  • publish(queue_name, body_json)

Usage:
    from kubemq_client import QueueClient
    from config import get_config
    
    # Initialize client
    config = get_config()
    client = QueueClient(config)
    
    # Connect to queue
    if client.connect():
        # Pull a message
        message = client.pull("video-processing")
        if message:
            try:
                # Process message
                print(f"Processing: {message.body}")
                # Acknowledge on success
                client.ack(message)
            except Exception as e:
                # Reject on failure
                client.reject(message)
        
        # Publish a message
        client.publish("video-processing", {"video_id": "123", "status": "completed"})
        
        # Close connection
        client.close()
"""

import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

# Add utils path for rabbitmq_client import
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "utils" / "py"))

try:
    from rabbitmq_client import RabbitMQClient, MockRabbitMQClient, create_client
except ImportError as e:
    logging.error(f"Failed to import rabbitmq_client: {e}")
    raise

logger = logging.getLogger(__name__)


@dataclass
class Message:
    """Message wrapper to hide RabbitMQ implementation details."""
    
    body: Dict[str, Any]
    queue_name: str
    delivery_tag: Optional[Any] = None
    _client: Optional['QueueClient'] = None
    
    def __repr__(self) -> str:
        """String representation of message."""
        return f"Message(queue={self.queue_name}, body={self.body})"


class QueueClient:
    """Queue client with KubeMQ-style interface wrapping RabbitMQ."""
    
    def __init__(self, config: Any):
        """Initialize queue client from configuration.
        
        Args:
            config: Application configuration with RabbitMQ settings
        """
        self.config = config
        self._client: Optional[RabbitMQClient] = None
        self._channel = None
        self._last_delivery_tag = None
        
        # Initialize RabbitMQ client with config parameters
        self._client = create_client(
            host=config.rabbitmq_host,
            port=config.rabbitmq_port,
            username=config.rabbitmq_username,
            password=config.rabbitmq_password,
            queue_name=config.rabbitmq_queue,
            use_mock=False  # Set to True for testing without RabbitMQ
        )
    
    def connect(self) -> bool:
        """Connect to the message queue.
        
        Returns:
            True if connection successful, False otherwise
        """
        if not self._client:
            logger.error("Client not initialized")
            return False
            
        success = self._client.connect()
        if success:
            self._channel = self._client.channel
            logger.info("Connected to message queue")
        else:
            logger.error("Failed to connect to message queue")
        
        return success
    
    def pull(self, queue_name: str) -> Optional[Message]:
        """Pull a single message from the queue.
        
        Args:
            queue_name: Name of the queue to pull from
            
        Returns:
            Message object if available, None otherwise
        """
        if not self._client or not self._channel:
            logger.warning("Client not connected")
            return None
        
        try:
            # Get message without auto-ack (we'll ack manually)
            method, properties, body = self._channel.basic_get(
                queue=queue_name,
                auto_ack=False
            )
            
            if method:
                # Parse message body
                data = json.loads(body.decode('utf-8'))
                
                # Create message wrapper
                message = Message(
                    body=data,
                    queue_name=queue_name,
                    delivery_tag=method.delivery_tag,
                    _client=self
                )
                
                # Store delivery tag for ack/reject
                self._last_delivery_tag = method.delivery_tag
                
                logger.debug(f"Pulled message from {queue_name}: {data.get('video_id', 'unknown')}")
                return message
            
            return None
            
        except Exception as e:
            logger.error(f"Error pulling message from {queue_name}: {e}")
            return None
    
    def ack(self, message: Message) -> bool:
        """Acknowledge a message.
        
        Args:
            message: Message to acknowledge
            
        Returns:
            True if acknowledged successfully
        """
        if not self._channel:
            logger.warning("Client not connected")
            return False
        
        try:
            if message.delivery_tag:
                self._channel.basic_ack(delivery_tag=message.delivery_tag)
                logger.debug(f"Acknowledged message: {message}")
                return True
            else:
                logger.warning("Message has no delivery tag")
                return False
                
        except Exception as e:
            logger.error(f"Error acknowledging message: {e}")
            return False
    
    def reject(self, message: Message, requeue: bool = True) -> bool:
        """Reject a message.
        
        Args:
            message: Message to reject
            requeue: Whether to requeue the message
            
        Returns:
            True if rejected successfully
        """
        if not self._channel:
            logger.warning("Client not connected")
            return False
        
        try:
            if message.delivery_tag:
                self._channel.basic_nack(
                    delivery_tag=message.delivery_tag,
                    requeue=requeue
                )
                logger.debug(f"Rejected message (requeue={requeue}): {message}")
                return True
            else:
                logger.warning("Message has no delivery tag")
                return False
                
        except Exception as e:
            logger.error(f"Error rejecting message: {e}")
            return False
    
    def publish(self, queue_name: str, body_json: Dict[str, Any]) -> bool:
        """Publish a message to a queue.
        
        Args:
            queue_name: Name of the queue to publish to
            body_json: Message body as JSON dictionary
            
        Returns:
            True if published successfully
        """
        if not self._client:
            logger.warning("Client not connected")
            return False
        
        # Update routing key for specific queue
        original_routing_key = self._client.routing_key
        self._client.routing_key = queue_name
        
        try:
            success = self._client.send_message(body_json, persistent=True)
            if success:
                logger.debug(f"Published message to {queue_name}: {body_json.get('video_id', 'unknown')}")
            return success
            
        finally:
            # Restore original routing key
            self._client.routing_key = original_routing_key
    
    def close(self) -> None:
        """Close the queue connection."""
        if self._client:
            self._client.close()
            logger.info("Queue connection closed")
    
    def __enter__(self):
        """Context manager entry."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()


class MockQueueClient:
    """Mock queue client for testing without a message queue server."""
    
    def __init__(self, config: Any):
        """Initialize mock queue client."""
        self.config = config
        self.queues: Dict[str, list] = {}
        self.connected = False
        logger.info("Using mock queue client for testing")
    
    def connect(self) -> bool:
        """Mock connect."""
        self.connected = True
        logger.info("Mock queue client connected")
        return True
    
    def pull(self, queue_name: str) -> Optional[Message]:
        """Mock pull message."""
        if not self.connected:
            return None
        
        if queue_name not in self.queues:
            self.queues[queue_name] = []
        
        if self.queues[queue_name]:
            data = self.queues[queue_name].pop(0)
            message = Message(
                body=data,
                queue_name=queue_name,
                delivery_tag=f"mock-tag-{id(data)}",
                _client=self
            )
            logger.debug(f"Mock pulled message from {queue_name}: {data}")
            return message
        
        return None
    
    def ack(self, message: Message) -> bool:
        """Mock acknowledge."""
        logger.debug(f"Mock acknowledged message: {message}")
        return True
    
    def reject(self, message: Message, requeue: bool = True) -> bool:
        """Mock reject."""
        if requeue and message.queue_name in self.queues:
            self.queues[message.queue_name].append(message.body)
        logger.debug(f"Mock rejected message (requeue={requeue}): {message}")
        return True
    
    def publish(self, queue_name: str, body_json: Dict[str, Any]) -> bool:
        """Mock publish."""
        if not self.connected:
            return False
        
        if queue_name not in self.queues:
            self.queues[queue_name] = []
        
        self.queues[queue_name].append(body_json)
        logger.debug(f"Mock published to {queue_name}: {body_json}")
        return True
    
    def close(self) -> None:
        """Mock close."""
        self.connected = False
        logger.info("Mock queue client closed")
    
    def __enter__(self):
        """Context manager entry."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()


def create_queue_client(config: Any, use_mock: bool = False) -> QueueClient:
    """Factory function to create appropriate queue client.
    
    Args:
        config: Application configuration
        use_mock: Force use of mock client for testing
        
    Returns:
        QueueClient or MockQueueClient instance
    """
    if use_mock or not config.rabbitmq_host:
        return MockQueueClient(config)
    return QueueClient(config)


# Example usage
if __name__ == "__main__":
    from config import get_config
    
    # Setup logging
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Get configuration
    config = get_config()
    
    # Create and use client
    with create_queue_client(config, use_mock=True) as client:
        # Publish a test message
        client.publish("test-queue", {
            "video_id": "test-123",
            "status": "pending",
            "input_path": "/tmp/test.mp4"
        })
        
        # Pull and process the message
        message = client.pull("test-queue")
        if message:
            print(f"Received message: {message}")
            # Process message...
            client.ack(message)
        else:
            print("No messages available")
