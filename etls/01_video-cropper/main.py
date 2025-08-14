"""main.py – video cropper service entry point

ETL entrypoint that wires args/config and delegates to src/service.py
which contains the 01_video-cropper service orchestration.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from config.config import ServiceConfig
from pathlib import Path as _Path
import sys as _sys

# Ensure shared utils are importable (etls/utils/py)
_service_dir = _Path(__file__).parent
_etls_root = _service_dir.parent
_repo_root = _etls_root.parent
_candidate_utils = [
	_etls_root / "utils" / "py",
	_repo_root / "etls" / "utils" / "py",
	_repo_root / "utils" / "py",
]
for _p in _candidate_utils:
	if _p.exists():
		_sys.path.insert(0, str(_p))
		break

from logging_utils import setup_logging as setup_root_logging
from src.service import service_mode, StructuredLogger, PLATFORM_ID, SERVICE_ID, SERVICE_VERSION


def setup_logging(log_level: str = "INFO") -> None:
	setup_root_logging(log_level)


def main() -> None:
	parser = argparse.ArgumentParser(
		description="Video Cropper ETL Service - Processes videos from message queue"
	)
	parser.add_argument(
		"--config",
		type=Path,
		help="Path to .env configuration file",
	)
	parser.add_argument(
		"--log-level",
		default="INFO",
		choices=["DEBUG", "INFO", "WARNING", "ERROR"],
		help="Logging level (default: INFO)",
	)
	parser.add_argument(
		"--message-limit",
		type=int,
		help="Maximum number of messages to process before exiting (for job-based lifecycle)",
	)
	parser.add_argument(
		"--version",
		action="version",
		version=f"{PLATFORM_ID}/{SERVICE_ID} v{SERVICE_VERSION}",
	)

	args = parser.parse_args()

	# Setup logging
	setup_logging(args.log_level)
	logger = StructuredLogger("main")

	logger.info(
		"Starting video cropper service",
		config_file=str(args.config) if args.config else "default",
		message_limit=args.message_limit,
	)

	try:
		# Load configuration
		config = ServiceConfig.from_env(args.config)
		config.validate()

		# Run service mode
		service_mode(config, message_limit=args.message_limit)

	except ValueError as e:
		logger.critical("Configuration error", error=str(e))
		sys.exit(1)
	except KeyboardInterrupt:
		logger.info("Service interrupted by user")
		sys.exit(0)
	except Exception as e:
		logger.critical("Service failed", error=str(e), traceback=traceback.format_exc())
		sys.exit(1)


if __name__ == "__main__":
	main()
