"""rabbitmq_client.py – RabbitMQ messaging client

Provides a lightweight client for sending and receiving messages
through RabbitMQ for ETL pipeline coordination.
"""

import json
import logging
from typing import Any, Dict, Optional, Callable

try:
    import pika
    from pika.exchange_type import ExchangeType
    RABBITMQ_AVAILABLE = True
except ImportError:
    RABBITMQ_AVAILABLE = False
    pika = None  # type: ignore

logger = logging.getLogger(__name__)


class RabbitMQClient:
    """Client for RabbitMQ messaging operations."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 5672,
        username: str = "guest",
        password: str = "guest",
        queue_name: str = "video-processing",
        exchange: str = "",
        routing_key: Optional[str] = None,
    ):
        """Initialize RabbitMQ client.
        
        Args:
            host: RabbitMQ server host
            port: RabbitMQ server port
            username: Authentication username
            password: Authentication password
            queue_name: Queue name for messaging
            exchange: Exchange name (empty for default)
            routing_key: Routing key (defaults to queue_name)
        """
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.queue_name = queue_name
        self.exchange = exchange
        self.routing_key = routing_key or queue_name
        
        self.connection: Optional[pika.BlockingConnection] = None
        self.channel: Optional[pika.channel.Channel] = None

        if not RABBITMQ_AVAILABLE:
            logger.warning("pika library not available - RabbitMQ messaging disabled")

    def connect(self) -> bool:
        """Connect to RabbitMQ server.
        
        Returns:
            True if connected successfully
        """
        if not RABBITMQ_AVAILABLE:
            return False

        try:
            credentials = pika.PlainCredentials(self.username, self.password)
            parameters = pika.ConnectionParameters(
                host=self.host,
                port=self.port,
                credentials=credentials,
                heartbeat=600,
                blocked_connection_timeout=300,
            )
            
            self.connection = pika.BlockingConnection(parameters)
            self.channel = self.connection.channel()
            
            # Declare queue (creates if doesn't exist)
            self.channel.queue_declare(queue=self.queue_name, durable=True)
            
            logger.info(f"Connected to RabbitMQ at {self.host}:{self.port}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to connect to RabbitMQ: {e}")
            return False

    def send_message(self, data: Dict[str, Any], persistent: bool = True) -> bool:
        """Send a message to the queue.
        
        Args:
            data: Message data as dictionary
            persistent: Make message persistent
            
        Returns:
            True if message sent successfully
        """
        if not self.channel:
            logger.warning("RabbitMQ not connected")
            return False

        try:
            properties = pika.BasicProperties(
                delivery_mode=2 if persistent else 1,  # 2 = persistent
                content_type="application/json",
            )
            
            self.channel.basic_publish(
                exchange=self.exchange,
                routing_key=self.routing_key,
                body=json.dumps(data),
                properties=properties,
            )
            
            logger.debug(f"Message sent: {data.get('video_id', 'unknown')}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            return False

    def receive_message(self, auto_ack: bool = False) -> Optional[Dict[str, Any]]:
        """Receive a single message from the queue.
        
        Args:
            auto_ack: Automatically acknowledge message
            
        Returns:
            Message data or None if no message
        """
        if not self.channel:
            logger.warning("RabbitMQ not connected")
            return None

        try:
            method, properties, body = self.channel.basic_get(
                queue=self.queue_name,
                auto_ack=auto_ack
            )
            
            if method:
                data = json.loads(body.decode('utf-8'))
                logger.debug(f"Message received: {data.get('video_id', 'unknown')}")
                
                if not auto_ack:
                    self.channel.basic_ack(delivery_tag=method.delivery_tag)
                    
                return data
                
            return None
            
        except Exception as e:
            logger.error(f"Error receiving message: {e}")
            return None

    def consume_messages(
        self,
        callback: Callable[[Dict[str, Any]], None],
        auto_ack: bool = False
    ) -> None:
        """Start consuming messages with a callback.
        
        Args:
            callback: Function to call for each message
            auto_ack: Automatically acknowledge messages
        """
        if not self.channel:
            logger.warning("RabbitMQ not connected")
            return

        def wrapper(ch, method, properties, body):
            try:
                data = json.loads(body.decode('utf-8'))
                logger.debug(f"Processing message: {data.get('video_id', 'unknown')}")
                
                callback(data)
                
                if not auto_ack:
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                    
            except Exception as e:
                logger.error(f"Error processing message: {e}")
                if not auto_ack:
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)

        try:
            self.channel.basic_qos(prefetch_count=1)
            self.channel.basic_consume(
                queue=self.queue_name,
                on_message_callback=wrapper,
                auto_ack=auto_ack
            )
            
            logger.info("Starting message consumption...")
            self.channel.start_consuming()
            
        except KeyboardInterrupt:
            logger.info("Stopping message consumption...")
            self.channel.stop_consuming()
        except Exception as e:
            logger.error(f"Error in message consumption: {e}")

    def close(self) -> None:
        """Close the RabbitMQ connection."""
        if self.connection and not self.connection.is_closed:
            try:
                self.connection.close()
                logger.info("RabbitMQ connection closed")
            except Exception as e:
                logger.error(f"Error closing RabbitMQ connection: {e}")


class MockRabbitMQClient:
    """Mock client for testing without RabbitMQ server."""

    def __init__(self, **kwargs):
        """Initialize mock client."""
        self.queue_name = kwargs.get("queue_name", "video-processing")
        self.messages = []
        logger.info("Using mock RabbitMQ client for testing")

    def connect(self) -> bool:
        """Mock connect."""
        logger.info("Mock RabbitMQ connected")
        return True

    def send_message(self, data: Dict[str, Any], persistent: bool = True) -> bool:
        """Mock send message."""
        self.messages.append(data)
        logger.debug(f"Mock message sent: {data}")
        return True

    def receive_message(self, auto_ack: bool = False) -> Optional[Dict[str, Any]]:
        """Mock receive message."""
        if self.messages:
            msg = self.messages.pop(0)
            logger.debug(f"Mock message received: {msg}")
            return msg
        return None

    def consume_messages(
        self,
        callback: Callable[[Dict[str, Any]], None],
        auto_ack: bool = False
    ) -> None:
        """Mock consume messages."""
        while self.messages:
            msg = self.messages.pop(0)
            callback(msg)

    def close(self) -> None:
        """Mock close."""
        logger.info("Mock RabbitMQ connection closed")


def create_client(
    host: Optional[str] = None,
    use_mock: bool = False,
    **kwargs
) -> RabbitMQClient:
    """Factory function to create appropriate RabbitMQ client.
    
    Args:
        host: RabbitMQ server host
        use_mock: Force use of mock client
        **kwargs: Additional client parameters
        
    Returns:
        RabbitMQClient or MockRabbitMQClient instance
    """
    if use_mock or not host or not RABBITMQ_AVAILABLE:
        return MockRabbitMQClient(**kwargs)
    return RabbitMQClient(host=host, **kwargs)
