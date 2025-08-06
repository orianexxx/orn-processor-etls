"""main.py – video cropper service entry point

Main entry point for the video cropper ETL service.
Can run in batch mode (process local files) or service mode (consume from queue).
"""

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional

# Add utils directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "utils" / "py"))

from .config import ServiceConfig
from .border_crop import BorderCropProcessor
from rabbitmq_client import create_client as create_mq_client
from s3_client import S3Client


def setup_logging(log_level: str = "INFO") -> None:
    """Configure logging for the service."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def process_video(
    processor: BorderCropProcessor,
    input_path: Path,
    output_dir: Path,
    s3_upload_client: Optional[S3Client] = None,
    upload_prefix: str = "processed/",
) -> Dict[str, Any]:
    """Process a single video file.
    
    Args:
        processor: BorderCropProcessor instance
        input_path: Input video path
        output_dir: Output directory
        s3_upload_client: Optional S3 client for uploading to oriane-crops
        upload_prefix: S3 prefix for uploads
        
    Returns:
        Processing result dictionary
    """
    result = {
        "input": str(input_path),
        "status": "failed",
        "output": None,
        "s3_key": None,
        "error": None,
    }
    
    try:
        # Process video
        output_path = output_dir / input_path.name
        processed_path = processor.crop_video(input_path, output_path)
        result["output"] = str(processed_path)
        result["status"] = "success"
        
        # Upload to S3 if configured
        if s3_upload_client and processed_path.exists():
            s3_key = f"{upload_prefix}{processed_path.name}"
            s3_upload_client.upload_file(
                local_path=str(processed_path),
                bucket="oriane-crops",
                key=s3_key
            )
            result["s3_key"] = s3_key
                
    except Exception as e:
        logging.error(f"Failed to process {input_path}: {e}")
        result["error"] = str(e)
    
    return result


def batch_process(
    config: ServiceConfig,
    input_paths: List[Path],
    output_dir: Path,
) -> None:
    """Process videos in batch mode.
    
    Args:
        config: Service configuration
        input_paths: List of input video paths
        output_dir: Output directory
    """
    processor = BorderCropProcessor(config)
    
    if not processor.is_available():
        logging.error("ffmpeg not available")
        sys.exit(1)
    
    # Initialize S3 client for uploading to oriane-crops
    s3_upload_client = None
    if config.s3_bucket or config.s3_region:
        try:
            s3_upload_client = S3Client(
                bucket_name="oriane-crops",
                region=config.s3_region,
            )
        except Exception as e:
            logging.warning(f"Could not initialize S3 upload client: {e}")
    
    results = []
    for input_path in input_paths:
        if not input_path.exists():
            logging.warning(f"File not found: {input_path}")
            continue
            
        result = process_video(processor, input_path, output_dir, s3_upload_client)
        results.append(result)
        
    # Print summary
    success = sum(1 for r in results if r["status"] == "success")
    logging.info(f"Processed {success}/{len(results)} videos successfully")


def service_mode(config: ServiceConfig) -> None:
    """Run in service mode, consuming messages from queue.
    
    Args:
        config: Service configuration
    """
    processor = BorderCropProcessor(config)
    
    if not processor.is_available():
        logging.error("ffmpeg not available")
        sys.exit(1)
    
    # Initialize clients
    mq_client = create_mq_client(
        host=config.rabbitmq_host,
        port=config.rabbitmq_port,
        username=config.rabbitmq_username,
        password=config.rabbitmq_password,
        queue_name=config.rabbitmq_queue,
    )
    
    # Initialize S3 clients for download (oriane-contents) and upload (oriane-crops)
    s3_download_client = None
    s3_upload_client = None
    try:
        s3_download_client = S3Client(
            bucket_name="oriane-contents",
            region=config.s3_region,
        )
        logging.info("Connected to oriane-contents bucket for downloads")
    except Exception as e:
        logging.error(f"Failed to connect to oriane-contents: {e}")
        sys.exit(1)
    
    try:
        s3_upload_client = S3Client(
            bucket_name="oriane-crops",
            region=config.s3_region,
        )
        logging.info("Connected to oriane-crops bucket for uploads")
    except Exception as e:
        logging.error(f"Failed to connect to oriane-crops: {e}")
        sys.exit(1)
    
    if not mq_client.connect():
        logging.error("Failed to connect to RabbitMQ")
        sys.exit(1)
    
    def process_message(message: Dict[str, Any]) -> None:
        """Process a single message from the queue."""
        video_id = message.get("video_id", "unknown")
        input_s3_key = message.get("input_s3_key")
        
        if not input_s3_key:
            logging.error(f"No input_s3_key in message for {video_id}")
            return
        
        logging.info(f"Processing video {video_id} from {input_s3_key}")
        
        try:
            # Download from S3 oriane-contents bucket
            local_path = config.tmp_dir / "downloads" / f"{video_id}_{Path(input_s3_key).name}"
            local_path.parent.mkdir(parents=True, exist_ok=True)
            
            s3_download_client.download_file(
                bucket="oriane-contents",
                key=input_s3_key,
                local_path=str(local_path)
            )
            logging.info(f"Downloaded {input_s3_key} to {local_path}")
            
            # Process video
            output_dir = config.tmp_dir / "output"
            output_dir.mkdir(parents=True, exist_ok=True)
            
            result = process_video(
                processor,
                local_path,
                output_dir,
                s3_upload_client,
                upload_prefix=f"processed/{video_id}/",
            )
            
            # Send result to next queue if configured
            if result["status"] == "success" and result["s3_key"]:
                next_message = {
                    "video_id": video_id,
                    "cropped_s3_key": result["s3_key"],
                    "original_s3_key": input_s3_key,
                }
                # Could send to next queue here
                logging.info(f"Successfully processed {video_id}")
            
            # Cleanup local files
            if local_path.exists():
                local_path.unlink()
            output_path = Path(result["output"]) if result["output"] else None
            if output_path and output_path.exists():
                output_path.unlink()
                
        except Exception as e:
            logging.error(f"Failed to process message for {video_id}: {e}")
    
    try:
        logging.info("Starting service mode - waiting for messages...")
        mq_client.consume_messages(process_message)
    except KeyboardInterrupt:
        logging.info("Shutting down service...")
    finally:
        mq_client.close()


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Video Cropper ETL Service")
    parser.add_argument(
        "--mode",
        choices=["batch", "service"],
        default="batch",
        help="Operation mode",
    )
    parser.add_argument(
        "--input",
        nargs="+",
        type=Path,
        help="Input video files (batch mode)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("./output"),
        help="Output directory (batch mode)",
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
        help="Logging level",
    )
    
    args = parser.parse_args()
    
    # Load configuration
    config = ServiceConfig.from_env(args.config)
    config.validate()
    
    # Setup logging
    setup_logging(args.log_level)
    
    if args.mode == "batch":
        if not args.input:
            logging.error("No input files specified for batch mode")
            sys.exit(1)
        
        args.output.mkdir(parents=True, exist_ok=True)
        batch_process(config, args.input, args.output)
    else:
        service_mode(config)


if __name__ == "__main__":
    main()
