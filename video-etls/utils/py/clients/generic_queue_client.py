#!/usr/bin/env python3
"""
Generic Queue Client for ETL Services

Provides a unified interface for different queue implementations (SQS, RabbitMQ, etc.)
"""

import json
import logging
import os
from typing import Dict, Any, Optional, Protocol, runtime_checkable
from abc import ABC, abstractmethod


@runtime_checkable
class QueueClient(Protocol):
    """Protocol for queue client implementations"""
    
    def receive_message(self, queue_url: str, max_messages: int = 1, 
                       wait_time_seconds: int = 10, visibility_timeout: int = 300) -> Dict[str, Any]:
        """Receive messages from queue"""
        ...
    
    def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        """Delete message from queue"""
        ...


class SQSQueueClient:
    """SQS implementation of QueueClient protocol"""
    
    def __init__(self, aws_access_key_id: Optional[str] = None, 
                 aws_secret_access_key: Optional[str] = None,
                 region_name: str = 'us-east-1'):
        """
        Initialize SQS client
        
        Args:
            aws_access_key_id: AWS access key (defaults to env var)
            aws_secret_access_key: AWS secret key (defaults to env var)
            region_name: AWS region
        """
        try:
            import boto3
        except ImportError:
            raise ImportError("boto3 is required for SQS client. Install with: pip install boto3")
        
        self.logger = logging.getLogger(__name__)
        
        # Initialize SQS client
        session_kwargs = {'region_name': region_name}
        
        if aws_access_key_id and aws_secret_access_key:
            session_kwargs.update({
                'aws_access_key_id': aws_access_key_id,
                'aws_secret_access_key': aws_secret_access_key
            })
        
        self.sqs_client = boto3.client('sqs', **session_kwargs)
        self.logger.info(f"SQS client initialized for region {region_name}")
    
    def receive_message(self, queue_url: str, max_messages: int = 1, 
                       wait_time_seconds: int = 10, visibility_timeout: int = 300) -> Dict[str, Any]:
        """
        Receive messages from SQS queue
        
        Args:
            queue_url: SQS queue URL
            max_messages: Maximum number of messages to receive
            wait_time_seconds: Long polling wait time
            visibility_timeout: Message visibility timeout
            
        Returns:
            SQS response dictionary
        """
        return self.sqs_client.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=wait_time_seconds,
            VisibilityTimeout=visibility_timeout
        )
    
    def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        """
        Delete message from SQS queue
        
        Args:
            queue_url: SQS queue URL
            receipt_handle: Message receipt handle
        """
        self.sqs_client.delete_message(
            QueueUrl=queue_url,
            ReceiptHandle=receipt_handle
        )


class RabbitMQQueueClient:
    """RabbitMQ implementation of QueueClient protocol"""
    
    def __init__(self, connection_url: Optional[str] = None):
        """
        Initialize RabbitMQ client
        
        Args:
            connection_url: RabbitMQ connection URL (defaults to env var)
        """
        self.logger = logging.getLogger(__name__)
        self.connection_url = connection_url or os.getenv('RABBITMQ_URL', 'amqp://localhost')
        
        # Import RabbitMQ client from existing code
        try:
            from .rabbitmq_client import RabbitMQClient as RMQClient
            self.rmq_client = RMQClient()
        except ImportError as e:
            self.logger.error(f"Failed to import RabbitMQ client: {e}")
            raise
        
        self.logger.info("RabbitMQ client initialized")
    
    def receive_message(self, queue_url: str, max_messages: int = 1, 
                       wait_time_seconds: int = 10, visibility_timeout: int = 300) -> Dict[str, Any]:
        """
        Receive messages from RabbitMQ queue
        
        Args:
            queue_url: Queue name (for RabbitMQ, this is the queue name)
            max_messages: Maximum number of messages to receive (RabbitMQ gets one at a time)
            wait_time_seconds: Wait time (not directly applicable to RabbitMQ)
            visibility_timeout: Not directly applicable to RabbitMQ
            
        Returns:
            SQS-compatible response dictionary
        """
        # Connect if not already connected
        if not hasattr(self.rmq_client, '_connection') or not self.rmq_client._connection:
            self.rmq_client.connect()
        
        # Pull message from RabbitMQ
        message = self.rmq_client.pull(queue_url)
        
        if message:
            # Convert to SQS-compatible format
            return {
                'Messages': [{
                    'MessageId': message.id,
                    'Body': message.body,
                    'ReceiptHandle': message.id  # Use message ID as receipt handle
                }]
            }
        else:
            return {}  # No messages available
    
    def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        """
        Delete message from RabbitMQ queue (acknowledge message)
        
        Args:
            queue_url: Queue name
            receipt_handle: Message ID (used as receipt handle)
        """
        # For RabbitMQ, we need to acknowledge the message
        # This is a simplified implementation - in practice, you'd need to track messages
        self.logger.debug(f"Acknowledging message {receipt_handle} from queue {queue_url}")
        # Note: Actual implementation would need message tracking for proper ACK


class MockQueueClient:
    """Mock queue client for testing"""
    
    def __init__(self, messages: Optional[list] = None):
        """
        Initialize mock client
        
        Args:
            messages: List of mock messages to return
        """
        self.logger = logging.getLogger(__name__)
        self.messages = messages or []
        self.message_index = 0
        
    def receive_message(self, queue_url: str, max_messages: int = 1, 
                       wait_time_seconds: int = 10, visibility_timeout: int = 300) -> Dict[str, Any]:
        """Return mock messages"""
        if self.message_index < len(self.messages):
            message = self.messages[self.message_index]
            self.message_index += 1
            
            return {
                'Messages': [{
                    'MessageId': f'mock-msg-{self.message_index}',
                    'Body': json.dumps(message) if isinstance(message, dict) else str(message),
                    'ReceiptHandle': f'mock-receipt-{self.message_index}'
                }]
            }
        else:
            return {}  # No more messages
    
    def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        """Mock message deletion"""
        self.logger.debug(f"Mock deleted message {receipt_handle}")


def create_queue_client(client_type: str = 'sqs', **kwargs) -> QueueClient:
    """
    Factory function to create queue clients
    
    Args:
        client_type: Type of client ('sqs', 'rabbitmq', 'mock')
        **kwargs: Client-specific configuration
        
    Returns:
        QueueClient implementation
    """
    client_type = client_type.lower()
    
    if client_type == 'sqs':
        return SQSQueueClient(**kwargs)
    elif client_type == 'rabbitmq':
        return RabbitMQQueueClient(**kwargs)
    elif client_type == 'mock':
        return MockQueueClient(**kwargs)
    else:
        raise ValueError(f"Unsupported client type: {client_type}") 