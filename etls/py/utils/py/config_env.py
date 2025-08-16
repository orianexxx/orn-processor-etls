"""config_env.py – Shared helpers for reading and validating env vars.

Use these helpers in ETL config modules for consistent, typed parsing and
clear error messages when variables are missing or malformed.
"""

from __future__ import annotations

import os
from typing import Optional, Iterable

__all__ = [
    "ConfigurationError",
    "get_required",
    "get_int",
    "get_float",
    "get_bool",
    "get_enum",
]


class ConfigurationError(ValueError):
    """Raised when configuration is missing or invalid."""


def get_required(name: str) -> str:
    """Get a required string env var or raise ConfigurationError."""
    value = os.getenv(name)
    if value is None or value == "":
        raise ConfigurationError(f"Missing required environment variable: {name}")
    return value


def get_int(name: str, default: Optional[int] = None) -> int:
    """Get an integer env var, with optional default; raise on missing/invalid."""
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(f"Missing required integer environment variable: {name}")
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigurationError(f"Invalid integer for {name}: {raw}")


def get_float(name: str, default: Optional[float] = None) -> float:
    """Get a float env var, with optional default; raise on missing/invalid."""
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(f"Missing required float environment variable: {name}")
        return default
    try:
        return float(raw)
    except ValueError:
        raise ConfigurationError(f"Invalid float for {name}: {raw}")


def get_bool(name: str, default: bool) -> bool:
    """Get a boolean env var, accepting common truthy values; fallback to default."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def get_enum(name: str, allowed: Iterable[str], default: Optional[str] = None) -> str:
    """Get an enum-like env var restricted to allowed values.

    Values are compared case-sensitively by default. Provide normalized
    allowed values if you need case-insensitivity.
    """
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(f"Missing required environment variable: {name}")
        raw = default
    if raw not in allowed:
        allowed_list = ", ".join(sorted(set(allowed)))
        raise ConfigurationError(f"Invalid value for {name}: {raw}. Allowed: {allowed_list}")
    return raw

