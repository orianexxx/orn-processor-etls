"""s3_paths.py – Common S3 path utilities for ETLs

Shared helpers for validating platform/code identifiers and building or parsing
canonical S3 keys that can be reused across 01/02/03 ETLs.
"""

from __future__ import annotations

import re
from typing import Tuple


# Valid platforms and code patterns for S3 path validation
VALID_PLATFORMS = {
	"youtube",
	"vimeo",
	"instagram",
	"tiktok",
	"facebook",
	"twitter",
	"oriane",
}

CODE_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
MAX_CODE_LENGTH = 100


def sanitize_s3_key_component(component: str) -> str:
	"""Sanitize S3 key component to prevent path traversal.

	Raises ValueError when invalid.
	"""
	if ".." in component or "/" in component or "\\" in component:
		raise ValueError("Invalid S3 key component: contains path traversal characters")

	component = component.strip()
	if not component:
		raise ValueError("S3 key component cannot be empty")

	return component


def validate_platform_code(platform: str, code: str) -> Tuple[str, str]:
	"""Validate and sanitize platform and code values.

	Returns sanitized values suitable for S3 key construction.
	"""
	platform_norm = platform.lower().strip()
	if platform_norm not in VALID_PLATFORMS:
		raise ValueError(
			f"Invalid platform: {platform_norm}. Must be one of: {', '.join(VALID_PLATFORMS)}"
		)

	code_norm = code.strip()
	if not code_norm:
		raise ValueError("Code cannot be empty")
	if len(code_norm) > MAX_CODE_LENGTH:
		raise ValueError(
			f"Code too long: {len(code_norm)} characters (max: {MAX_CODE_LENGTH})"
		)
	if not CODE_PATTERN.match(code_norm):
		raise ValueError(
			"Invalid code format: {0}. Must contain only alphanumeric characters, "
			"underscores, and hyphens".format(code_norm)
		)

	sanitized_platform = sanitize_s3_key_component(platform_norm)
	sanitized_code = sanitize_s3_key_component(code_norm)
	return sanitized_platform, sanitized_code


def parse_s3_input_path(s3_key: str) -> Tuple[str, str]:
	"""Parse an S3 input path to extract platform and code.

	Expected minimal format: <platform>/<code>/<filename>
	"""
	key_norm = s3_key.strip("/")
	parts = key_norm.split("/")
	if len(parts) < 3:
		raise ValueError(
			f"Invalid S3 input path format: {s3_key}. Expected: <platform>/<code>/video.mp4"
		)

	platform = parts[0]
	code = parts[1]
	return validate_platform_code(platform, code)


def build_s3_output_path(platform: str, code: str, filename: str = "video.mp4") -> str:
	"""Build an output S3 key with validated components.

	Returns: <platform>/<code>/<filename>
	"""
	platform_s, code_s = validate_platform_code(platform, code)
	filename_s = sanitize_s3_key_component(filename)
	return f"{platform_s}/{code_s}/{filename_s}"


