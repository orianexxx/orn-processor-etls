"""rabbitmq_client.py – RabbitMQ messaging client

Provides a lightweight client for sending and receiving messages
through RabbitMQ for ETL pipeline coordination.
"""

import json
import logging
import os
import socket
import time
from datetime import datetime, timedelta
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
        # Connection extras
        virtual_host: str = "/",
        protocol: Optional[str] = None,  # amqp | amqps
        # DLQ configuration
        enable_dlq: bool = True,
        dlq_name: Optional[str] = None,
        dlq_exchange: Optional[str] = None,
        max_retries: int = 3,
        retry_ttl_base: int = 5000,  # Base TTL in milliseconds
        retry_ttl_multiplier: float = 2.0,  # Exponential backoff multiplier
        retry_ttl_max: int = 300000,  # Maximum TTL (5 minutes)
        permanent_dlq_name: Optional[str] = None,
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
            virtual_host: RabbitMQ virtual host (default: '/')
            protocol: 'amqp' or 'amqps' (TLS)
            enable_dlq: Enable dead letter queue support
            dlq_name: Dead letter queue name (defaults to queue_name + '.dlq')
            dlq_exchange: DLQ exchange name (defaults to 'dlx')
            max_retries: Maximum retry attempts before sending to permanent DLQ
            retry_ttl_base: Base TTL for retry messages in milliseconds
            retry_ttl_multiplier: Multiplier for exponential backoff
            retry_ttl_max: Maximum TTL for retry messages
            permanent_dlq_name: Permanent DLQ for messages that exceed max retries
        """
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.queue_name = queue_name
        self.exchange = exchange
        self.routing_key = routing_key or queue_name
        
        # Connection extras
        self.virtual_host = virtual_host or "/"
        self.protocol = (protocol or "amqp").lower()
        
        # DLQ configuration
        self.enable_dlq = enable_dlq
        self.dlq_name = dlq_name or f"{queue_name}.dlq"
        # Use default exchange for DLQ to avoid exchange declare permissions
        self.dlq_exchange = ""
        # Default exchange routes by queue name
        self.dlq_routing_key = self.dlq_name
        self.max_retries = max_retries
        self.retry_ttl_base = retry_ttl_base
        self.retry_ttl_multiplier = retry_ttl_multiplier
        self.retry_ttl_max = retry_ttl_max
        self.permanent_dlq_name = permanent_dlq_name or f"{queue_name}.failed"
        
        # Retry queue configuration
        self.retry_queue_name = f"{queue_name}.retry"
        # Publish to retry queue via default exchange to avoid exchange declares
        self.retry_exchange = ""
        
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
            # Attempt to resolve the host early to provide clearer errors and fallbacks
            resolved_host = self.host
            try:
                socket.getaddrinfo(self.host, self.port)
            except socket.gaierror:
                # Fallbacks: localhost -> 127.0.0.1, optional env override
                if self.host in ("localhost", "ip6-localhost"):
                    resolved_host = "127.0.0.1"
                    logger.warning("RabbitMQ host '%s' not resolvable, falling back to %s", self.host, resolved_host)
                else:
                    fb = os.getenv("RABBITMQ_FALLBACK_HOST")
                    if fb:
                        resolved_host = fb
                        logger.warning("RabbitMQ host '%s' not resolvable, using fallback %s", self.host, resolved_host)
                    else:
                        logger.error("RabbitMQ host '%s' not resolvable and no fallback provided", self.host)
                        # Proceed anyway and let pika raise a meaningful error
            
            credentials = pika.PlainCredentials(self.username, self.password)
            ssl_options = None
            if self.protocol == "amqps":
                import ssl
                context = ssl.create_default_context()
                ssl_options = pika.SSLOptions(context)

            parameters = pika.ConnectionParameters(
                host=resolved_host,
                port=self.port,
                virtual_host=self.virtual_host,
                credentials=credentials,
                heartbeat=600,
                blocked_connection_timeout=300,
                connection_attempts=3,
                retry_delay=2.0,
                ssl_options=ssl_options,
            )

            self.connection = pika.BlockingConnection(parameters)
            self.channel = self.connection.channel()
            
            # Setup DLQ infrastructure if enabled. If setup fails due to
            # permissions (e.g., cannot declare queues), continue without
            # DLQ to allow the service to connect and operate.
            if self.enable_dlq:
                try:
                    self._setup_dlq_infrastructure()
                except Exception as setup_error:
                    logger.warning(
                        "DLQ setup failed; continuing without DLQ: %s", setup_error
                    )
                    # Disable DLQ features for this client instance
                    self.enable_dlq = False
                    # If broker closed the channel on error, reopen a fresh channel
                    try:
                        if self.connection and not self.connection.is_closed:
                            self.channel = self.connection.channel()
                    except Exception:
                        pass
            
            # Declare main queue with DLQ settings if enabled
            queue_args = {}
            if self.enable_dlq:
                # Use default exchange by omitting x-dead-letter-exchange or setting to ""
                queue_args = {
                    "x-dead-letter-exchange": self.dlq_exchange,
                    "x-dead-letter-routing-key": self.dlq_routing_key,
                }
            
            self.channel.queue_declare(
                queue=self.queue_name,
                durable=True,
                arguments=queue_args
            )
            
            logger.info(f"Connected to RabbitMQ at {self.host}:{self.port}")
            if self.enable_dlq:
                logger.info(f"DLQ enabled: {self.dlq_name}, max retries: {self.max_retries}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to connect to RabbitMQ: {e}")
            return False

    def _setup_dlq_infrastructure(self) -> None:
        """Setup DLQ exchanges, queues and bindings."""
        if not self.channel:
            return
        
        try:
            # Default-exchange-mode: no exchange declares required
            
            # Ensure DLQ queue exists without requiring configure perms
            self.channel.queue_declare(
                queue=self.dlq_name,
                passive=True,
            )
            
            # Declare retry queue only if retries are enabled
            if self.max_retries > 0:
                # Ensure retry queue exists (passive check only)
                self.channel.queue_declare(
                    queue=self.retry_queue_name,
                    passive=True,
                )
            
            # Declare permanent DLQ only when retries are enabled
            if self.max_retries > 0:
                # Ensure permanent DLQ exists (passive check only)
                self.channel.queue_declare(
                    queue=self.permanent_dlq_name,
                    passive=True,
                )
            
            # Default exchange routes directly by queue name; no bindings needed
            
            logger.info("DLQ infrastructure setup completed")
            
        except Exception as e:
            # Do not fail the connection on topology permissions; disable DLQ gracefully
            logger.warning(
                "DLQ infrastructure setup failed; disabling DLQ for this run: %s", e
            )
            self.enable_dlq = False
            # Channel might be closed by broker on error; caller will reopen if needed
            return

    def calculate_exponential_backoff(self, retry_count: int) -> int:
        """Calculate exponential backoff time based on retry count.
        
        Args:
            retry_count: Current retry attempt number
            
        Returns:
            Backoff time in milliseconds
        """
        if retry_count <= 0:
            return self.retry_ttl_base
        
        # Calculate exponential backoff
        backoff = int(self.retry_ttl_base * (self.retry_ttl_multiplier ** retry_count))
        
        # Cap at maximum TTL
        return min(backoff, self.retry_ttl_max)

    def send_to_dlq(
        self,
        data: Any,
        failure_reason: str,
        retry_count: int = 0,
        original_error: Optional[str] = None,
        retry_after_ms: Optional[int] = None
    ) -> bool:
        """Send a message to the Dead Letter Queue with retry metadata.
        
        Args:
            data: Original message data
            failure_reason: Reason for the failure
            retry_count: Current retry attempt count
            original_error: Original error message/traceback
            retry_after_ms: Custom retry delay in milliseconds (uses exponential backoff if None)
            
        Returns:
            True if message sent to DLQ successfully
        """
        if not self.channel or not self.enable_dlq:
            logger.warning("RabbitMQ not connected or DLQ not enabled")
            return False
        
        try:
            # Build a tolerant label for logs
            if isinstance(data, dict):
                msg_label = data.get('video_id', 'unknown')
            elif isinstance(data, list):
                msg_label = f"batch[{len(data)}]"
            else:
                msg_label = type(data).__name__

            # Check if max retries exceeded
            if retry_count >= self.max_retries:
                # Send to permanent DLQ
                logger.warning(
                    f"Message exceeded max retries ({self.max_retries}), "
                    f"sending to permanent DLQ: {msg_label}"
                )
                
                headers = {
                    "x-death-reason": failure_reason,
                    "x-retry-count": retry_count,
                    "x-original-error": original_error or "Unknown",
                    "x-failed-at": datetime.utcnow().isoformat(),
                    "x-max-retries-exceeded": True,
                }
                
                properties = pika.BasicProperties(
                    delivery_mode=2,  # Persistent
                    content_type="application/json",
                    headers=headers,
                    timestamp=int(time.time()),
                )
                
                self.channel.basic_publish(
                    exchange="",  # Use default exchange for direct queue routing
                    routing_key=self.permanent_dlq_name,
                    body=json.dumps(data),
                    properties=properties,
                )
                
                logger.info(f"Message sent to permanent DLQ: {msg_label}")
                return True
            
            # Calculate retry delay
            if retry_after_ms is None:
                retry_after_ms = self.calculate_exponential_backoff(retry_count)
            
            # Prepare headers with retry metadata
            headers = {
                "x-death-reason": failure_reason,
                "x-retry-count": retry_count + 1,
                "x-original-error": original_error or "Unknown",
                "x-last-retry-at": datetime.utcnow().isoformat(),
                "x-next-retry-after-ms": retry_after_ms,
            }
            
            # Add original message timestamp if not present (only for dict payloads)
            if isinstance(data, dict) and "x-original-timestamp" not in data:
                headers["x-original-timestamp"] = datetime.utcnow().isoformat()
            
            properties = pika.BasicProperties(
                delivery_mode=2,  # Persistent
                content_type="application/json",
                headers=headers,
                timestamp=int(time.time()),
                expiration=str(retry_after_ms),  # Per-message TTL override
            )
            
            # Send to retry queue only when there are retries left
            if self.max_retries > 0 and retry_count < self.max_retries:
                self.channel.basic_publish(
                    exchange=self.retry_exchange,
                    routing_key=self.retry_queue_name,
                    body=json.dumps(data),
                    properties=properties,
                )
            else:
                # If retries are disabled or exhausted, send directly to DLQ (or permanent DLQ when enabled)
                target_queue = self.permanent_dlq_name if self.max_retries > 0 else self.dlq_name
                properties = pika.BasicProperties(
                    delivery_mode=2,
                    content_type="application/json",
                    timestamp=int(time.time()),
                )
                self.channel.basic_publish(
                    exchange="",
                    routing_key=target_queue,
                    body=json.dumps(data),
                    properties=properties,
                )
            
            logger.info(
                f"Message sent to DLQ for retry #{retry_count + 1} "
                f"(retry after {retry_after_ms}ms): {msg_label}"
            )
            return True
            
        except Exception as e:
            logger.error(f"Error sending message to DLQ: {e}")
            return False

    def get_retry_count_from_headers(self, properties) -> int:
        """Extract retry count from message headers.
        
        Args:
            properties: Message properties from RabbitMQ
            
        Returns:
            Retry count (0 if not found)
        """
        if properties and properties.headers:
            return properties.headers.get("x-retry-count", 0)
        return 0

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

    def receive_message(self, auto_ack: bool = False) -> Optional[Any]:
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
                if isinstance(data, dict):
                    logger.debug(f"Message received: {data.get('video_id', 'unknown')}")
                elif isinstance(data, list):
                    logger.debug(f"Message received (batch size={len(data)})")
                else:
                    logger.debug("Message received (unknown shape)")
                
                if not auto_ack:
                    self.channel.basic_ack(delivery_tag=method.delivery_tag)
                    
                return data
                
            return None
            
        except Exception as e:
            logger.error(f"Error receiving message: {e}")
            return None

    def consume_messages(
        self,
        callback: Callable[[Any], None],
        auto_ack: bool = False,
        idle_timeout_seconds: float = 5.0,
    ) -> None:
        """Start consuming messages with a callback.
        
        Args:
            callback: Function to call for each message
            auto_ack: Automatically acknowledge messages
        """
        if not self.channel:
            logger.warning("RabbitMQ not connected")
            return

        # Use generator-based consumption with inactivity timeout so we can exit when idle
        try:
            assert self.channel is not None
            self.channel.basic_qos(prefetch_count=1)

            logger.info("Starting message consumption...")
            last_activity = time.time()

            for method, properties, body in self.channel.consume(
                queue=self.queue_name,
                inactivity_timeout=idle_timeout_seconds,
            ):
                # Inactivity tick
                if method is None:
                    if time.time() - last_activity >= idle_timeout_seconds:
                        logger.warning(
                            f"No messages received for {idle_timeout_seconds}s - exiting consumption"
                        )
                        # Cancel consumer and break
                        try:
                            self.channel.cancel()
                        except Exception:
                            pass
                        break
                    continue

                try:
                    data = json.loads(body.decode('utf-8'))
                    if isinstance(data, dict):
                        logger.debug(f"Processing message: {data.get('video_id', 'unknown')}")
                    elif isinstance(data, list):
                        logger.debug(f"Processing batch of {len(data)} messages")
                    else:
                        logger.debug("Processing message (unknown shape)")

                    # Get retry count from headers
                    retry_count = self.get_retry_count_from_headers(properties)

                    # Add retry information to data if present
                    if retry_count > 0:
                        retry_meta = {
                            'retry_count': retry_count,
                            'headers': dict(properties.headers) if properties.headers else {}
                        }
                        if isinstance(data, dict):
                            data['_retry_metadata'] = retry_meta
                        elif isinstance(data, list):
                            for item in data:
                                if isinstance(item, dict):
                                    item['_retry_metadata'] = retry_meta

                    callback(data)

                    if not auto_ack:
                        self.channel.basic_ack(delivery_tag=method.delivery_tag)

                    last_activity = time.time()

                except Exception as e:
                    logger.error(f"Error processing message: {e}")
                    if not auto_ack:
                        # If DLQ is enabled, send to DLQ instead of requeuing
                        if self.enable_dlq:
                            retry_count = self.get_retry_count_from_headers(properties)
                            # Attempt to parse body again for DLQ payload
                            try:
                                parsed = json.loads(body.decode('utf-8'))
                            except Exception:
                                parsed = {'raw': body.decode('utf-8', errors='ignore')}
                            self.send_to_dlq(
                                data=parsed,
                                failure_reason="Message processing failed",
                                retry_count=retry_count,
                                original_error=str(e)
                            )
                            # Acknowledge the message to remove it from the main queue
                            self.channel.basic_ack(delivery_tag=method.delivery_tag)
                        else:
                            # Default behavior: requeue the message
                            self.channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
            
        except KeyboardInterrupt:
            logger.info("Stopping message consumption...")
            try:
                if self.channel:
                    self.channel.cancel()
            except Exception:
                pass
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
        self.enable_dlq = kwargs.get("enable_dlq", True)
        self.dlq_name = kwargs.get("dlq_name", f"{self.queue_name}.dlq")
        self.max_retries = kwargs.get("max_retries", 3)
        self.retry_ttl_base = kwargs.get("retry_ttl_base", 5000)
        self.retry_ttl_multiplier = kwargs.get("retry_ttl_multiplier", 2.0)
        self.retry_ttl_max = kwargs.get("retry_ttl_max", 300000)
        self.permanent_dlq_name = kwargs.get("permanent_dlq_name", f"{self.queue_name}.failed")
        self.messages = []
        self.dlq_messages = []
        self.failed_messages = []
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

    def calculate_exponential_backoff(self, retry_count: int) -> int:
        """Calculate exponential backoff time based on retry count."""
        if retry_count <= 0:
            return self.retry_ttl_base
        backoff = int(self.retry_ttl_base * (self.retry_ttl_multiplier ** retry_count))
        return min(backoff, self.retry_ttl_max)

    def send_to_dlq(
        self,
        data: Dict[str, Any],
        failure_reason: str,
        retry_count: int = 0,
        original_error: Optional[str] = None,
        retry_after_ms: Optional[int] = None
    ) -> bool:
        """Mock send to DLQ."""
        if retry_count >= self.max_retries:
            self.failed_messages.append({
                "data": data,
                "reason": failure_reason,
                "retry_count": retry_count,
                "error": original_error,
            })
            logger.debug(f"Mock message sent to permanent DLQ: {data}")
        else:
            self.dlq_messages.append({
                "data": data,
                "reason": failure_reason,
                "retry_count": retry_count + 1,
                "error": original_error,
                "retry_after_ms": retry_after_ms or self.calculate_exponential_backoff(retry_count),
            })
            logger.debug(f"Mock message sent to DLQ for retry: {data}")
        return True

    def get_retry_count_from_headers(self, properties) -> int:
        """Mock get retry count from headers."""
        return 0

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
