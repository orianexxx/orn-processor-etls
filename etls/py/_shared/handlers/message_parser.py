"""message_parser.py – Common message normalization and validation utilities.

Provides a robust `MessageParser` that accepts strings, dicts, and wrapped
batch formats, and normalizes them to a single dictionary.

The parser rejects true batch payloads at this layer; batches should be
expanded by the consumer and each item processed individually.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

# Import MessageValidationError using importlib to avoid path conflicts
import importlib.util
from pathlib import Path

_current_dir = Path(__file__).parent
_message_handler_spec = importlib.util.spec_from_file_location(
    "message_handler", _current_dir / "message_handler.py"
)
_message_handler = importlib.util.module_from_spec(_message_handler_spec)
_message_handler_spec.loader.exec_module(_message_handler)

MessageValidationError = _message_handler.MessageValidationError


class MessageParser:
    """Handles parsing and validation of incoming messages.

    - Accepts raw JSON strings or python objects
    - Unwraps common wrappers: {items|messages|records|batch: [...]} → rejected here
    - Unwraps embedded payloads: {message|data|payload: {...}}
    - Returns a normalized dict
    """

    @staticmethod
    def parse_message(message: Any) -> Dict[str, Any]:
        """Parse and normalize a single message.

        Raises:
            MessageValidationError: When input is a batch or unsupported format.
        """
        # Reject batch lists at this layer
        if isinstance(message, list):
            raise MessageValidationError(
                "Batch messages should be processed individually"
            )

        # Reject dict wrappers that contain lists
        if isinstance(message, dict):
            for wrapper_key in ("items", "messages", "records", "batch"):
                inner = message.get(wrapper_key)
                if isinstance(inner, list):
                    raise MessageValidationError(
                        "Wrapped batch messages should be processed individually"
                    )

        # Parse string JSON
        if isinstance(message, str):
            try:
                parsed = json.loads(message)
                if isinstance(parsed, dict):
                    message = parsed
                elif isinstance(parsed, list):
                    raise MessageValidationError(
                        "String-encoded batch messages should be processed individually"
                    )
            except json.JSONDecodeError:
                raise MessageValidationError("Invalid JSON in string message")

        if not isinstance(message, dict):
            raise MessageValidationError(f"Unsupported message type: {type(message)}")

        # Unwrap embedded payloads
        for embed_key in ("message", "data", "payload"):
            embedded = message.get(embed_key)
            if isinstance(embedded, dict):
                message = embedded
                break
            if isinstance(embedded, str):
                try:
                    parsed = json.loads(embedded)
                    if isinstance(parsed, dict):
                        message = parsed
                        break
                except json.JSONDecodeError:
                    continue

        return message

    @staticmethod
    def extract_message_fields(
        message: Dict[str, Any],
    ) -> Tuple[str, Optional[str], str, str]:
        """Extract common required fields from a normalized message.

        Returns:
            (video_id, job_id, platform, code)
        """

        def first_key(d: Dict[str, Any], keys: List[str]) -> Optional[Any]:
            for k in keys:
                if k in d:
                    return d[k]
            return None

        video_id = (
            first_key(message, ["video_id", "videoId", "id", "code"]) or "unknown"
        )
        job_id = first_key(message, ["job_id", "jobId", "job"])
        platform_raw = first_key(message, ["platform"])  # required
        code_raw = first_key(message, ["code"])  # required

        if not platform_raw or not code_raw:
            raise MessageValidationError("Missing required field: platform/code")

        return (
            str(video_id),
            (str(job_id) if job_id is not None else None),
            str(platform_raw),
            str(code_raw),
        )
