"""main.py – video cropper service entry point

ETL entrypoint that wires args/config and delegates to src/service.py
which contains the 01_video-cropper service orchestration.
"""

from __future__ import annotations

import argparse
import sys
import traceback
import importlib.util
from pathlib import Path

# Calculate paths
_src_dir = Path(__file__).parent  # src/
_service_dir = _src_dir.parent  # 01_video-cropper/
_acquisition_root = _service_dir.parent  # acquisition/
_py_root = _acquisition_root.parent  # etls/python/
_shared_root = _py_root / "_shared"  # etls/python/_shared/

# Import ServiceConfig using importlib to avoid path conflicts
_config_spec = importlib.util.spec_from_file_location(
    "service_config", _service_dir / "config" / "config.py"
)
_service_config = importlib.util.module_from_spec(_config_spec)
_config_spec.loader.exec_module(_service_config)

ServiceConfig = _service_config.ServiceConfig
_logging_spec = importlib.util.spec_from_file_location(
    "shared_logging", _shared_root / "logging.py"
)
_shared_logging = importlib.util.module_from_spec(_logging_spec)
_logging_spec.loader.exec_module(_shared_logging)

import service as service_module

service_mode = service_module.service_mode
ServiceStructuredLogger = service_module.ServiceStructuredLogger
PLATFORM_ID = service_module.PLATFORM_ID
SERVICE_ID = service_module.SERVICE_ID
SERVICE_VERSION = service_module.SERVICE_VERSION


def setup_logging(log_level: str = "INFO") -> None:
    _shared_logging.setup_logging(log_level)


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
    logger = ServiceStructuredLogger("main")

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
        logger.critical(
            "Service failed", error=str(e), traceback=traceback.format_exc()
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
