"""logging_utils.py – Common structured logging helpers for ETLs."""

from __future__ import annotations

import logging
from typing import Any, Dict


class StructuredLogger:
    """Structured logger with optional standardized fields.

    Provides a consistent interface used across ETLs while allowing
    service-specific context fields via kwargs.
    """

    def __init__(
        self,
        name: str,
        platform: str | None = None,
        service: str | None = None,
        version: str | None = None,
    ):
        self.logger = logging.getLogger(name)
        self.platform = platform
        self.service = service
        self.version = version

    def _format_message(self, message: str, **kwargs: Any) -> str:
        context: Dict[str, Any] = {
            "platform": self.platform,
            "service": self.service,
            "version": self.version,
            **kwargs,
        }
        context_str = " ".join(
            [f"{k}={v}" for k, v in context.items() if v is not None]
        )
        return f"[{context_str}] {message}"

    def debug(self, message: str, **kwargs: Any) -> None:
        self.logger.debug(self._format_message(message, **kwargs))

    def info(self, message: str, **kwargs: Any) -> None:
        self.logger.info(self._format_message(message, **kwargs))

    def warning(self, message: str, **kwargs: Any) -> None:
        self.logger.warning(self._format_message(message, **kwargs))

    def error(self, message: str, **kwargs: Any) -> None:
        self.logger.error(self._format_message(message, **kwargs))

    def critical(self, message: str, **kwargs: Any) -> None:
        self.logger.critical(self._format_message(message, **kwargs))


def setup_logging(log_level: str = "INFO") -> None:
    """Configure root logging level and format."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
