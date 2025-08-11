"""
SDK Adapter module to initialize and manage AsyncOrianeExtractionSDK.
"""

from typing import Optional
from pathlib import Path

# Try to import the actual SDK, fallback to mock if not available
try:
    from oriane_extraction_sdk import AsyncOrianeExtractionSDK, SDKConfig
    from oriane_extraction_sdk.core import ProcessingResult
    SDK_AVAILABLE = True
except ImportError:
    SDK_AVAILABLE = False
    # Mock classes for when SDK is not available
    class MockSDKConfig:
        def __init__(self, **kwargs):
            for key, value in kwargs.items():
                setattr(self, key, value)

    class MockAsyncOrianeExtractionSDK:
        def __init__(self, config=None):
            self.config = config
            self.initialization_error = None

        async def initialize_async(self):
            return True

        def cleanup_temp_files(self):
            pass

    class MockProcessingResult:
        def __init__(self):
            self.success = True
            self.video_path = None

        def to_dict(self):
            return {"mock": True, "message": "SDK not available"}

    AsyncOrianeExtractionSDK = MockAsyncOrianeExtractionSDK
    SDKConfig = MockSDKConfig
    ProcessingResult = MockProcessingResult
from app.config import settings
from app.utils.logging import get_unified_logger, get_sdk_logger

# Use unified logger for this adapter
logger = get_unified_logger(__name__)
# Create SDK-specific logger adapter
sdk_logger = get_sdk_logger()

# Global SDK instance for lazy initialization
_sdk_instance: Optional[AsyncOrianeExtractionSDK] = None

async def get_sdk() -> AsyncOrianeExtractionSDK:
    """
    Lazily initialize and return the AsyncOrianeExtractionSDK configured from Settings.
    """
    global _sdk_instance

    if _sdk_instance is None:
        sdk_logger.info(
            "Initializing AsyncOrianeExtractionSDK from settings",
            operation="sdk_initialization",
            settings_loaded=True
        )

        # Load SDK configuration from extraction_sdk/.env defaults, then override with app settings
        extraction_sdk_env = Path("extraction_sdk/.env")
        if extraction_sdk_env.exists():
            sdk_config = SDKConfig.from_env(str(extraction_sdk_env))
            sdk_logger.info(
                "Loaded SDK configuration from extraction_sdk/.env",
                operation="sdk_config_load",
                env_file=str(extraction_sdk_env)
            )
        else:
            sdk_logger.warning(
                "extraction_sdk/.env not found, using default SDK configuration",
                operation="sdk_config_fallback"
            )
            sdk_config = SDKConfig()

        # Override SDK config with app-specific settings where needed
        sdk_config.tmp_dir = Path(settings.OUTPUT_ROOT) / "tmp"
        sdk_config.frames_dir = Path(settings.OUTPUT_ROOT) / "frames"
        sdk_config.crop_enabled = settings.CROP_ENABLED
        sdk_config.dedup_enabled = settings.DEDUP_ENABLED
        sdk_config.max_workers = settings.MAX_WORKERS
        sdk_config.batch_size = settings.BATCH_SIZE
        sdk_config.model_name = settings.CLIP_MODEL
        sdk_config.test_mode = settings.DEBUG  # Use debug mode as test mode

        sdk_logger.debug(
            "SDK configuration created",
            operation="sdk_config",
            tmp_dir=str(sdk_config.tmp_dir),
            frames_dir=str(sdk_config.frames_dir),
            crop_enabled=sdk_config.crop_enabled,
            dedup_enabled=sdk_config.dedup_enabled,
            max_workers=sdk_config.max_workers,
            batch_size=sdk_config.batch_size,
            model_name=sdk_config.model_name,
            test_mode=sdk_config.test_mode,
            # Critical settings for frame extraction
            scene_thresh=sdk_config.scene_thresh,
            min_frames=sdk_config.min_frames,
            solid_std_thresh=sdk_config.solid_std_thresh,
            tolerance=sdk_config.tolerance
        )

        # Initialize the SDK
        _sdk_instance = AsyncOrianeExtractionSDK(config=sdk_config)

        # Start background initialization
        sdk_logger.info("Starting SDK async initialization", operation="sdk_async_init")
        success = await _sdk_instance.initialize_async()

        if not success:
            sdk_logger.error(
                "Failed to initialize SDK",
                operation="sdk_initialization_failed",
                error=_sdk_instance.initialization_error
            )
            raise RuntimeError(f"SDK initialization failed: {_sdk_instance.initialization_error}")

        sdk_logger.info(
            "AsyncOrianeExtractionSDK initialized successfully",
            operation="sdk_initialization_complete",
            success=True
        )

    return _sdk_instance


async def start_sdk() -> None:
    """
    Start the SDK (initialize it).
    """
    sdk_logger.info("Starting SDK service", operation="sdk_startup")
    await get_sdk()
    sdk_logger.info("SDK service started successfully", operation="sdk_startup_complete")


async def close_sdk() -> None:
    """
    Close and cleanup the SDK.
    """
    global _sdk_instance

    if _sdk_instance is not None:
        sdk_logger.info("Closing SDK service", operation="sdk_shutdown")

        # Cleanup temp files
        sdk_logger.debug("Cleaning up SDK temporary files", operation="sdk_cleanup")
        _sdk_instance.cleanup_temp_files()

        # The SDK doesn't have explicit close/shutdown methods,
        # but the destructor will handle cleanup
        _sdk_instance = None

        sdk_logger.info("SDK service closed successfully", operation="sdk_shutdown_complete")
    else:
        sdk_logger.debug("SDK service was not initialized, nothing to close", operation="sdk_shutdown_noop")


def map_processing_result_to_dict(result: ProcessingResult) -> dict:
    """
    Utility to map ProcessingResult to a dictionary.
    """
    return result.to_dict()

def map_processing_result_to_response(result: ProcessingResult) -> dict:
    """
    Utility to map ProcessingResult to API response format.
    """
    response_dict = result.to_dict()

    # Add additional API-specific fields if needed
    response_dict["status"] = "success" if result.success else "error"
    response_dict["video_name"] = Path(result.video_path).name if result.video_path else None

    return response_dict
