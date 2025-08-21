#!/usr/bin/env python3
"""Command-line interface for the Image Embeddings Processor."""

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import List, Dict, Any

# Add the parent directory to Python path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src import (
    ImageEmbeddingProcessor,
    ImageEmbeddingConfig,
    EmbeddingResult,
    find_image_files,
)


def setup_logging(verbose: bool = False, log_format: str = "plain") -> None:
    """Setup logging configuration."""
    level = logging.DEBUG if verbose else logging.INFO

    if log_format == "json":
        # JSON structured logging
        logging.basicConfig(
            level=level,
            format='{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s"}',
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
    else:
        # Human-readable logging
        logging.basicConfig(
            level=level,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )


def process_single_image(
    input_path: Path,
    config: ImageEmbeddingConfig,
    verbose: bool = False,
) -> Dict[str, Any]:
    """Process a single image and return results."""
    logger = logging.getLogger(__name__)

    if verbose:
        logger.info(f"Processing single image: {input_path}")

    # Create processor
    processor = ImageEmbeddingProcessor(config)

    # Process image
    start_time = time.time()
    result = processor.encode_image(input_path)
    processing_time = time.time() - start_time

    # Collect metrics
    input_size = input_path.stat().st_size

    return {
        "input_path": str(input_path),
        "success": result.success,
        "embedding_dimension": len(result.embedding) if result.embedding else None,
        "processing_time_seconds": round(processing_time, 3),
        "input_size_bytes": input_size,
        "error": result.error,
        "device_info": processor.get_device_info(),
        "model_name": config.model_name,
    }


def process_batch_images(
    input_paths: List[Path],
    config: ImageEmbeddingConfig,
    verbose: bool = False,
) -> Dict[str, Any]:
    """Process multiple images and return results."""
    logger = logging.getLogger(__name__)

    if verbose:
        logger.info(
            f"Processing {len(input_paths)} images with batch size {config.model_batch_size}"
        )

    # Create processor
    processor = ImageEmbeddingProcessor(config)

    # Process images
    start_time = time.time()
    results = processor.encode_images(input_paths)
    total_processing_time = time.time() - start_time

    # Calculate statistics
    successful_results = [r for r in results if r.success]
    failed_results = [r for r in results if not r.success]

    total_input_size = sum(p.stat().st_size for p in input_paths if p.exists())
    average_processing_time = (
        total_processing_time / len(input_paths) if input_paths else 0
    )
    throughput_mbps = (
        (total_input_size / (1024 * 1024)) / total_processing_time
        if total_processing_time > 0
        else 0
    )

    return {
        "total_images": len(input_paths),
        "processed_successfully": len(successful_results),
        "failed_images": len(failed_results),
        "success_rate": (
            (len(successful_results) / len(input_paths)) * 100 if input_paths else 0
        ),
        "total_processing_time_seconds": round(total_processing_time, 2),
        "average_processing_time_seconds": round(average_processing_time, 3),
        "throughput_mbps": round(throughput_mbps, 2),
        "total_input_size_mb": round(total_input_size / (1024 * 1024), 2),
        "device_info": processor.get_device_info(),
        "model_name": config.model_name,
        "batch_size": config.model_batch_size,
        "embedding_dimension": config.embedding_dimension,
        "success": len(failed_results) == 0,
        "image_results": [
            {
                "image_path": str(result.image_path),
                "success": result.success,
                "embedding_dimension": (
                    len(result.embedding) if result.embedding else None
                ),
                "error": result.error,
            }
            for result in results
        ],
    }


def save_embeddings_to_file(
    results: List[EmbeddingResult], output_file: Path, format: str = "json"
) -> None:
    """Save embeddings to file in specified format."""
    if format == "json":
        embeddings_data = []
        for result in results:
            if result.success and result.embedding:
                embeddings_data.append(
                    {
                        "image_path": str(result.image_path),
                        "embedding": result.embedding,
                    }
                )

        with open(output_file, "w") as f:
            json.dump(embeddings_data, f, indent=2)

    elif format == "npy":
        import numpy as np

        # Extract successful embeddings and paths
        embeddings = []
        paths = []

        for result in results:
            if result.success and result.embedding:
                embeddings.append(result.embedding)
                paths.append(str(result.image_path))

        if embeddings:
            # Save embeddings as numpy array
            np.save(output_file.with_suffix(".npy"), np.array(embeddings))

            # Save corresponding paths
            with open(output_file.with_suffix(".paths.txt"), "w") as f:
                for path in paths:
                    f.write(f"{path}\n")

    else:
        raise ValueError(f"Unsupported output format: {format}")


def main() -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Image Embeddings Processor - Generate embeddings from images using CLIP models",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process single image
  image-embeddings --input image.jpg --model jinaai/jina-clip-v2

  # Process single image with GPU
  image-embeddings --input image.jpg --device cuda --batch-size 64

  # Process batch images in directory
  image-embeddings --batch images/ --output embeddings.json

  # Process with custom model and save embeddings
  image-embeddings --batch images/ --model openai/clip-vit-base-patch32 --output embeddings.npy --format npy

  # Verbose output with JSON logging
  image-embeddings --input image.jpg --verbose --log-format json
        """,
    )

    # Input arguments
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--input", "-i", type=Path, help="Input image file")
    input_group.add_argument(
        "--batch", "-b", type=Path, help="Input directory for batch processing"
    )

    # Model configuration
    parser.add_argument(
        "--model",
        default="jinaai/jina-clip-v2",
        help="Model name to use (default: jinaai/jina-clip-v2)",
    )
    parser.add_argument(
        "--device",
        choices=["cpu", "cuda", "mps", "auto"],
        default="cpu",
        help="Device to use for inference (default: cpu)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=32,
        help="Batch size for processing multiple images (default: 32)",
    )
    parser.add_argument(
        "--dimension",
        type=int,
        default=512,
        help="Expected embedding dimension (default: 512)",
    )

    # Output options
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        help="Output file for batch processing results or embeddings",
    )
    parser.add_argument(
        "--format",
        choices=["json", "npy"],
        default="json",
        help="Output format for embeddings (default: json)",
    )
    parser.add_argument(
        "--save-embeddings",
        type=Path,
        help="Save raw embeddings to file (for batch processing)",
    )

    # Processing options
    parser.add_argument("--config", type=Path, help="Path to .env configuration file")
    parser.add_argument(
        "--recursive",
        action="store_true",
        default=True,
        help="Recursively search for images in batch mode (default: True)",
    )
    parser.add_argument(
        "--no-recursive",
        dest="recursive",
        action="store_false",
        help="Don't recursively search for images in batch mode",
    )

    # Output options
    parser.add_argument(
        "--metrics",
        action="store_true",
        help="Enable detailed metrics collection and output",
    )
    parser.add_argument(
        "--save-metrics", type=Path, help="Save detailed metrics to JSON file"
    )

    # Logging options
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose output"
    )
    parser.add_argument(
        "--log-format",
        choices=["plain", "json"],
        default="plain",
        help="Log format (default: plain)",
    )
    parser.add_argument(
        "--quiet", "-q", action="store_true", help="Suppress all output except errors"
    )

    args = parser.parse_args()

    # Setup logging
    if not args.quiet:
        setup_logging(args.verbose, args.log_format)

    logger = logging.getLogger(__name__)

    try:
        # Validate inputs
        if args.input and not args.input.exists():
            logger.error(f"Input file does not exist: {args.input}")
            return 1

        if args.batch and not args.batch.exists():
            logger.error(f"Batch input path does not exist: {args.batch}")
            return 1

        # Setup configuration
        if args.config:
            config = ImageEmbeddingConfig.from_env_file(args.config)
        else:
            config = ImageEmbeddingConfig()

        # Override config with CLI arguments
        config.model_name = args.model
        config.model_device = args.device
        config.model_batch_size = args.batch_size
        config.embedding_dimension = args.dimension

        # Determine processing mode
        if args.input:
            # Single image processing
            result = process_single_image(
                input_path=args.input,
                config=config,
                verbose=args.verbose,
            )

            # Print results
            if not args.quiet:
                print(f"✅ Successfully processed: {args.input.name}")
                print(f"📊 Embedding dimension: {result['embedding_dimension']}")
                print(f"⏱️  Processing time: {result['processing_time_seconds']}s")
                print(f"🖥️  Device: {result['device_info']['device']}")
                print(f"🤖 Model: {result['model_name']}")

                if not result["success"]:
                    print(f"❌ Error: {result['error']}")

            # Save metrics if requested
            if args.save_metrics:
                with open(args.save_metrics, "w") as f:
                    json.dump(result, f, indent=2)
                if not args.quiet:
                    print(f"📋 Metrics saved to: {args.save_metrics}")

            # Print JSON metrics to stdout if --metrics flag is used
            if args.metrics and not args.save_metrics:
                print(json.dumps(result, indent=2))
                sys.stdout.flush()

            return 0 if result["success"] else 1

        else:
            # Batch processing
            try:
                image_files = find_image_files(args.batch, args.recursive)
            except ValueError as e:
                logger.error(str(e))
                return 1

            if not image_files:
                logger.error(f"No image files found in: {args.batch}")
                return 1

            if not args.quiet:
                print(f"🖼️ Found {len(image_files)} image(s) to process")

            # Process images
            result = process_batch_images(
                input_paths=image_files,
                config=config,
                verbose=args.verbose,
            )

            # Print summary
            if not args.quiet:
                print(f"\n📊 Processing Summary:")
                print(f"   Total Images: {result['total_images']}")
                print(f"   Processed Successfully: {result['processed_successfully']}")
                print(f"   Failed: {result['failed_images']}")
                print(f"   Success Rate: {result['success_rate']:.1f}%")
                print(f"   Total Time: {result['total_processing_time_seconds']}s")
                print(f"   Average Time: {result['average_processing_time_seconds']}s")
                print(f"   Throughput: {result['throughput_mbps']} MB/s")
                print(f"   Device: {result['device_info']['device']}")
                print(f"   Model: {result['model_name']}")
                print(f"   Batch Size: {result['batch_size']}")

                if result["success"]:
                    print(f"\n✅ All images processed successfully!")
                else:
                    print(f"\n⚠️  {result['failed_images']} image(s) failed to process")

            # Save results if requested
            if args.output:
                with open(args.output, "w") as f:
                    json.dump(result, f, indent=2)
                if not args.quiet:
                    print(f"📋 Results saved to: {args.output}")

            # Save embeddings if requested
            if args.save_embeddings:
                processor = ImageEmbeddingProcessor(config)
                embedding_results = processor.encode_images(image_files)
                save_embeddings_to_file(
                    embedding_results, args.save_embeddings, args.format
                )
                if not args.quiet:
                    print(f"🔢 Embeddings saved to: {args.save_embeddings}")

            # Save metrics if requested
            if args.save_metrics:
                with open(args.save_metrics, "w") as f:
                    json.dump(result, f, indent=2)
                if not args.quiet:
                    print(f"📋 Metrics saved to: {args.save_metrics}")

            # Print JSON metrics to stdout if --metrics flag is used
            if args.metrics and not args.save_metrics:
                print(json.dumps(result, indent=2))
                sys.stdout.flush()

            return 0 if result["success"] else 1

    except KeyboardInterrupt:
        logger.info("Processing interrupted by user")
        return 130

    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        if args.verbose:
            import traceback

            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())

