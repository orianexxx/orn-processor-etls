"""config_env.py – Shared helpers for reading and validating env vars."""

from __future__ import annotations

import os
from typing import Optional, Iterable
from pathlib import Path
from dotenv import load_dotenv

__all__ = [
    "ConfigurationError",
    "get_required",
    "get_int",
    "get_float",
    "get_bool",
    "get_enum",
    "get_log_level",
    "load_env_file",
]


class ConfigurationError(ValueError):
    """Raised when configuration is missing or invalid."""


def get_required(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise ConfigurationError(f"Missing required environment variable: {name}")
    return value


def get_int(name: str, default: Optional[int] = None) -> int:
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(
                f"Missing required integer environment variable: {name}"
            )
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigurationError(f"Invalid integer for {name}: {raw}")


def get_float(name: str, default: Optional[float] = None) -> float:
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(
                f"Missing required float environment variable: {name}"
            )
        return default
    try:
        return float(raw)
    except ValueError:
        raise ConfigurationError(f"Invalid float for {name}: {raw}")


def get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def get_enum(name: str, allowed: Iterable[str], default: Optional[str] = None) -> str:
    raw = os.getenv(name)
    if raw is None:
        if default is None:
            raise ConfigurationError(f"Missing required environment variable: {name}")
        raw = default
    if raw not in allowed:
        allowed_list = ", ".join(sorted(set(allowed)))
        raise ConfigurationError(
            f"Invalid value for {name}: {raw}. Allowed: {allowed_list}"
        )
    return raw


def get_log_level(name: str, default: str = "INFO") -> str:
    """Return validated, normalized log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)."""
    allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    raw = os.getenv(name, default)
    value = (raw or default).upper()
    if value not in allowed:
        allowed_list = ", ".join(sorted(allowed))
        raise ConfigurationError(
            f"Invalid value for {name}: {raw}. Allowed: {allowed_list}"
        )
    return value


def load_env_file(path: Optional[Path]) -> Optional[Path]:
    """Load a .env file if a path is provided and exists. Returns the loaded path."""
    if path is None:
        return None
    if not isinstance(path, Path):
        path = Path(path)
    if path.exists():
        load_dotenv(path)
        return path
    return None
