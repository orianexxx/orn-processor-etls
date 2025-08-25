"""Test the image embeddings processor with sample images."""

import tempfile
from pathlib import Path
from PIL import Image

import pytest

from src import ImageEmbeddingProcessor, ImageEmbeddingConfig, EmbeddingResult


class TestImageEmbeddingProcessor:
    """Test image embedding processor functionality."""

    @pytest.fixture
    def config(self):
        """Create a test configuration."""
        config = ImageEmbeddingConfig()
        # Override for CPU testing (no GPU required)
        config.model_device = "cpu"
        config.model_batch_size = 2  # Small batch for testing
        return config

    @pytest.fixture
    def processor(self, config):
        """Create an image embedding processor instance."""
        return ImageEmbeddingProcessor(config)

    @pytest.fixture
    def sample_images(self):
        """Create sample test images."""
        images = []
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)

            # Create different colored squares
            colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]

            for i, color in enumerate(colors):
                # Create a simple colored image
                img = Image.new("RGB", (224, 224), color=color)
                img_path = tmp_path / f"test_image_{i}.jpg"
                img.save(img_path)
                images.append(img_path)

            yield images

    def test_processor_initialization(self, processor, config):
        """Test processor initializes correctly."""
        assert (
            processor.is_available()
        ), "Processor should be available after initialization"
        assert processor.device.type == "cpu", "Should use CPU device for testing"
        assert processor.config.model_name == config.model_name

    def test_get_embedding_dimension(self, processor):
        """Test that embedding dimension is correct."""
        dim = processor.get_embedding_dimension()
        assert (
            dim == processor.config.embedding_dimension
        ), f"Expected {processor.config.embedding_dimension}D, got {dim}D"

    def test_single_image_encoding(self, processor, sample_images):
        """Test encoding a single image."""
        if not sample_images:
            pytest.skip("No sample images available")

        test_image = sample_images[0]
        result = processor.encode_image(test_image)

        # Verify result structure
        assert isinstance(result, EmbeddingResult), "Expected EmbeddingResult object"
        assert result.success, f"Image processing failed: {result.error}"
        assert (
            result.embedding is not None
        ), "Embedding should not be None for successful processing"
        assert (
            len(result.embedding) == processor.config.embedding_dimension
        ), "Embedding dimension mismatch"
        assert result.image_path == test_image, "Image path should match input"

        # Verify embedding properties
        embedding = result.embedding
        assert all(
            isinstance(x, float) for x in embedding
        ), "All embedding values should be floats"

        # Check if embedding is normalized (should be close to 1.0 for normalized vectors)
        import math

        magnitude = math.sqrt(sum(x * x for x in embedding))
        assert (
            abs(magnitude - 1.0) < 0.01
        ), "Embedding should be approximately normalized"

        print(f"✅ Successfully processed: {test_image.name}")
        print(f"📊 Embedding dimension: {len(embedding)}")
        print(f"📊 Embedding magnitude: {magnitude:.3f}")

    def test_batch_image_encoding(self, processor, sample_images):
        """Test encoding multiple images in batch."""
        if len(sample_images) < 2:
            pytest.skip("Need at least 2 sample images")

        results = processor.encode_images(sample_images[:3])  # Test with 3 images

        # Verify results
        assert len(results) == 3, "Should get one result per input image"

        successful_results = [r for r in results if r.success]
        assert (
            len(successful_results) > 0
        ), "At least one image should process successfully"

        # Test embeddings are different (colored squares should have different embeddings)
        embeddings = [r.embedding for r in successful_results if r.embedding]
        if len(embeddings) >= 2:
            # Simple check: embeddings shouldn't be identical
            assert (
                embeddings[0] != embeddings[1]
            ), "Different images should have different embeddings"

        print(
            f"✅ Successfully processed {len(successful_results)}/{len(results)} images"
        )
        for result in successful_results:
            print(f"📁 {result.image_path.name}: {len(result.embedding)}D embedding")

    def test_invalid_image_handling(self, processor):
        """Test handling of invalid/non-existent images."""
        # Test with non-existent file
        fake_path = Path("/non/existent/image.jpg")
        result = processor.encode_image(fake_path)

        assert not result.success, "Should fail for non-existent image"
        assert (
            result.embedding is None
        ), "Embedding should be None for failed processing"
        assert result.error is not None, "Error message should be provided"

        print(f"✅ Correctly handled invalid image: {result.error}")

    def test_device_info(self, processor):
        """Test device information reporting."""
        device_info = processor.get_device_info()

        assert "device" in device_info, "Device info should include device"
        assert "type" in device_info, "Device info should include type"
        assert device_info["type"] == "cpu", "Should report CPU device type"

        print(f"✅ Device info: {device_info}")

    def test_config_validation(self):
        """Test configuration validation."""
        # Valid config should work
        config = ImageEmbeddingConfig()
        assert config.model_batch_size > 0
        assert config.embedding_dimension > 0

        print("✅ Configuration validation passed")


if __name__ == "__main__":
    """Run tests directly for quick testing."""
    import sys
    import os

    # Add the package to Python path
    sys.path.insert(0, str(Path(__file__).parent.parent))

    # Run basic test
    try:
        # Create test config
        config = ImageEmbeddingConfig()
        config.model_device = "cpu"  # Force CPU for testing
        config.model_batch_size = 2

        print("🖼️ Creating image embedding processor...")
        processor = ImageEmbeddingProcessor(config)

        if not processor.is_available():
            print("❌ Processor not available. Check dependencies.")
            sys.exit(1)

        print(f"✅ Processor initialized successfully")
        print(f"🖥️  Device: {processor.device}")
        print(f"📊 Embedding dimension: {processor.get_embedding_dimension()}")

        # Create a simple test image
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_image = Path(tmp_dir) / "test.jpg"

            # Create a simple red square
            img = Image.new("RGB", (224, 224), color=(255, 0, 0))
            img.save(test_image)

            print(f"🖼️ Processing test image...")
            result = processor.encode_image(test_image)

            if result.success:
                print(f"✅ Success! Generated {len(result.embedding)}D embedding")

                # Test batch processing
                blue_image = Path(tmp_dir) / "test_blue.jpg"
                blue_img = Image.new("RGB", (224, 224), color=(0, 0, 255))
                blue_img.save(blue_image)

                print(f"🖼️ Processing batch of 2 images...")
                batch_results = processor.encode_images([test_image, blue_image])

                successful = sum(1 for r in batch_results if r.success)
                print(
                    f"✅ Batch processing: {successful}/{len(batch_results)} successful"
                )

            else:
                print(f"❌ Error: {result.error}")
                sys.exit(1)

    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)

    print("\n🎉 All basic tests passed!")

