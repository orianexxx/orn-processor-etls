#!/usr/bin/env python3
"""
Base Message Handler for ETL Services

Provides a base class and interfaces for message handling across different ETL services.
"""

import logging
import json
from typing import Dict, Any, Optional, Union
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum


class MessageValidationError(Exception):
    """Exception raised when message validation fails"""
    pass


class ProcessingError(Exception):
    """Exception raised when message processing fails"""
    pass


@dataclass
class BaseMessage:
    """Base message format that all ETL messages should inherit from"""
    
    def validate(self) -> None:
        """Validate message fields - to be implemented by subclasses"""
        pass
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'BaseMessage':
        """Create message from dictionary - to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement from_dict")
    
    @classmethod
    def from_json(cls, json_str: str) -> 'BaseMessage':
        """Create message from JSON string"""
        try:
            data = json.loads(json_str)
            return cls.from_dict(data)
        except json.JSONDecodeError as e:
            raise MessageValidationError(f"Invalid JSON format: {e}")


class BaseMessageHandler(ABC):
    """
    Abstract base class for message handlers
    
    Each ETL service should inherit from this and implement the abstract methods.
    """
    
    def __init__(self, logger_name: Optional[str] = None):
        """
        Initialize message handler
        
        Args:
            logger_name: Name for the logger (defaults to class name)
        """
        self.logger = logging.getLogger(logger_name or self.__class__.__name__)
    
    @abstractmethod
    def parse_message(self, message_data: Union[str, Dict[str, Any]]) -> BaseMessage:
        """
        Parse and validate incoming message
        
        Args:
            message_data: Raw message data (JSON string or dict)
            
        Returns:
            Validated message instance
            
        Raises:
            MessageValidationError: If message is invalid
        """
        pass
    
    @abstractmethod
    def process_message_content(self, message: BaseMessage) -> Any:
        """
        Process the actual message content
        
        Args:
            message: Validated message object
            
        Returns:
            Processing result
            
        Raises:
            ProcessingError: If processing fails
        """
        pass
    
    def process_message(self, message_data: Union[str, Dict[str, Any]]) -> bool:
        """
        Complete message processing flow - used by GenericJobProcessor
        
        Args:
            message_data: Raw message data
            
        Returns:
            bool: True if processing succeeded, False otherwise
        """
        try:
            # Parse message
            message = self.parse_message(message_data)
            self.logger.info(f"Message parsed successfully: {type(message).__name__}")
            
            # Process message content
            result = self.process_message_content(message)
            
            self.logger.info("Message processing completed successfully")
            return True
            
        except MessageValidationError as e:
            self.logger.error(f"Message validation failed: {e}")
            return False  # Don't retry invalid messages
            
        except ProcessingError as e:
            self.logger.error(f"Message processing failed: {e}")
            return False  # Let the job processor handle retries
            
        except Exception as e:
            self.logger.error(f"Unexpected error during message processing: {e}")
            return False
    
    def initialize(self) -> None:
        """Initialize the message handler (optional override)"""
        self.logger.info(f"Initializing {self.__class__.__name__}")
    
    def cleanup(self) -> None:
        """Clean up resources (optional override)"""
        self.logger.info(f"Cleaning up {self.__class__.__name__}")


class RetryableMessageHandler(BaseMessageHandler):
    """
    Message handler with built-in retry logic
    """
    
    def __init__(self, max_retries: int = 3, retry_delay: float = 1.0, logger_name: Optional[str] = None):
        """
        Initialize retryable message handler
        
        Args:
            max_retries: Maximum number of retry attempts
            retry_delay: Initial delay between retries
            logger_name: Name for the logger
        """
        super().__init__(logger_name)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
    
    def process_message_content(self, message: BaseMessage) -> Any:
        """
        Process message with retry logic
        
        Args:
            message: Validated message object
            
        Returns:
            Processing result
            
        Raises:
            ProcessingError: If processing fails after all retries
        """
        last_error = None
        
        for attempt in range(self.max_retries + 1):
            try:
                return self._process_message_attempt(message)
                
            except Exception as e:
                last_error = e
                
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * (2 ** attempt)  # Exponential backoff
                    self.logger.warning(
                        f"Processing attempt {attempt + 1} failed: {e}. "
                        f"Retrying in {wait_time}s..."
                    )
                    import time
                    time.sleep(wait_time)
                else:
                    self.logger.error(f"All {self.max_retries + 1} processing attempts failed")
        
        raise ProcessingError(f"Processing failed after {self.max_retries + 1} attempts: {last_error}")
    
    @abstractmethod
    def _process_message_attempt(self, message: BaseMessage) -> Any:
        """
        Single processing attempt - to be implemented by subclasses
        
        Args:
            message: Validated message object
            
        Returns:
            Processing result
        """
        pass 