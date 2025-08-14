"""main.py – video-to-frames ETL service entry point

Thin CLI entrypoint delegating orchestration to src/service.py, mirroring 01 ETL.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from config.config import ServiceConfig
from dotenv import load_dotenv

# Ensure shared utils are importable (etls/utils/py)
service_dir = Path(__file__).parent
etls_root = service_dir.parent
repo_root = etls_root.parent
candidate_utils_paths = [
	etls_root / "utils" / "py",
	repo_root / "etls" / "utils" / "py",
	repo_root / "utils" / "py",
]
for p in candidate_utils_paths:
	if p.exists():
		sys.path.insert(0, str(p))
		break

from logging_utils import setup_logging as setup_root_logging
from src.service import service_mode, StructuredLogger, PLATFORM_ID, SERVICE_ID, SERVICE_VERSION


def setup_logging(level: str = "INFO") -> None:
	setup_root_logging(level)


def main() -> None:
	parser = argparse.ArgumentParser(
		description="Video-to-Frames ETL Service - extracts frames from cropped videos"
	)
	parser.add_argument("--config", type=Path, help="Path to .env configuration file")
	parser.add_argument("--log-level", default=os.getenv("LOG_LEVEL", "INFO"))
	parser.add_argument("--message-limit", type=int, default=None)
	parser.add_argument(
		"--version",
		action="version",
		version=f"{PLATFORM_ID}/{SERVICE_ID} v{SERVICE_VERSION}",
	)
	args = parser.parse_args()

	# Load environment from provided config path, or default config/.env if present
	if args.config and args.config.exists():
		load_dotenv(args.config)
	else:
		default_env = Path(__file__).parent / "config" / ".env"
		if default_env.exists():
			load_dotenv(default_env)

	setup_logging(args.log_level)
	logger = StructuredLogger("main")
	logger.info("Starting video-to-frames service", message_limit=args.message_limit)

	config = ServiceConfig.from_env()
	service_mode(config, message_limit=args.message_limit)


if __name__ == "__main__":
	main()
