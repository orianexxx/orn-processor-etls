# 🖼️ Image Embeddings Processor

> **Production-grade independent Python package for generating image embeddings with CLIP models**

A high-performance, reusable processor that generates semantic embeddings from images using state-of-the-art CLIP models. Features batch processing, multiple model support, comprehensive metrics tracking, and flexible output formats. Designed to be used across multiple ETL pipelines (acquisition, search, etc.).

## 📚 **Technical Specifications**

- **Language**: Python 3.11+
- **Dependencies**: Poetry managed with torch, transformers, PIL
- **Architecture**: Independent package with batch processing
- **Models**: CLIP, Jina-CLIP, and other HuggingFace vision models
- **Devices**: CPU, CUDA, MPS with automatic detection
- **Output**: JSON, NumPy arrays with comprehensive metadata
- **Testing**: Unit tests, integration tests, and batch processing validation
- **Package Structure**: Clean imports with src/ organization

## 📝 **Documentation**

- [**README**](./README.md)
- [**Configuration Reference**](./config/env.sample)
- [**API Documentation**](./src/__init__.py)

## 🚀 **Features**

- 🖼️ **Multi-Model Support**: CLIP, Jina-CLIP, and custom HuggingFace models
- ⚡ **Batch Processing**: Configurable batch sizes for optimal performance
- 🎮 **GPU Acceleration**: CUDA and MPS support with automatic fallback
- 📊 **Comprehensive Metrics**: Detailed performance tracking and reports
- 💾 **Flexible Output**: JSON and NumPy formats with metadata
- 🧪 **Extensive Testing**: Unit, integration, and performance test suites
- 📦 **Independent Package**: Self-contained with clean dependency management
- 🔧 **Configurable**: 15+ environment variables for fine-tuning

## 🚀 **Quick Start**

### 💾 **Prerequisites**

- [Python 3.11+](https://www.python.org/)
- [Poetry](https://python-poetry.org/)
- Optional: CUDA-capable GPU for acceleration

### ✨ **Installation**

```bash
# Install dependencies
poetry install

# Setup configuration
cp config/env.sample config/.env
```

### ⚡ **Quick Test**

```bash
# Show CLI help and examples
python src/cli.py --help

# Process single image with default CPU model
python src/cli.py --input image.jpg --model jinaai/jina-clip-v2

# Process batch images with GPU acceleration
python src/cli.py --batch images/ --device cuda --output results.json

# Generate embeddings file for similarity search
python src/cli.py --batch images/ --save-embeddings embeddings.json --format json
```

## ⚙️ **Configuration**

### 🔧 **Environment Setup**

```bash
cp config/env.sample config/.env
```

### 🖥️ **Model Configuration**

Control model and device settings:

```bash
# =============================================================================
# IMAGE EMBEDDINGS PROCESSOR SETTINGS
# =============================================================================

# Model name from HuggingFace Hub
ORN_EMBEDDING_MODEL_NAME=jinaai/jina-clip-v2

# Device for inference: 'cpu', 'cuda', 'mps', or 'auto'
ORN_EMBEDDING_MODEL_DEVICE=cpu

# Batch size for processing (higher = faster but more memory)
ORN_EMBEDDING_BATCH_SIZE=32

# Expected embedding dimension (must match model)
ORN_EMBEDDING_DIMENSION=512

# Use FP16 precision for faster GPU processing
ORN_EMBEDDING_USE_FP16=auto
```

### 🎯 **Popular Model Options**

| Model                           | Dimension | Best For      | Speed  | Accuracy |
| ------------------------------- | --------- | ------------- | ------ | -------- |
| `jinaai/jina-clip-v2`           | 512       | **Balanced**  | Fast   | High     |
| `openai/clip-vit-base-patch32`  | 512       | Standard      | Fast   | Good     |
| `openai/clip-vit-large-patch14` | 768       | High accuracy | Slower | Highest  |

## 🎬 **Command Line Interface**

The processor includes a comprehensive CLI for easy standalone usage.

### 📋 **CLI Help**

```bash
# Show all available options and examples
python src/cli.py --help
```

### 🖼️ **Single Image Processing**

```bash
# Basic single image processing
python src/cli.py --input image.jpg

# With custom model and GPU acceleration
python src/cli.py --input image.jpg --model openai/clip-vit-base-patch32 --device cuda

# Save detailed metrics
python src/cli.py --input image.jpg --save-metrics metrics.json
```

### 📁 **Batch Processing**

```bash
# Process all images in directory
python src/cli.py --batch images/ --output results.json

# Process with GPU acceleration and save embeddings
python src/cli.py --batch images/ --device cuda --save-embeddings embeddings.json

# Custom batch size and model
python src/cli.py --batch images/ --batch-size 64 --model jinaai/jina-clip-v2

# Export embeddings as NumPy arrays
python src/cli.py --batch images/ --save-embeddings embeddings.npy --format npy
```

### 🔧 **Advanced Options**

```bash
# JSON structured logging
python src/cli.py --batch images/ --log-format json

# Quiet mode (errors only)
python src/cli.py --batch images/ --quiet

# Non-recursive directory search
python src/cli.py --batch images/ --no-recursive

# Verbose output with detailed metrics
python src/cli.py --batch images/ --verbose --metrics
```

### 📊 **CLI Output Examples**

**Single Image Processing:**

```
✅ Successfully processed: image.jpg
📊 Embedding dimension: 512
⏱️  Processing time: 0.234s
🖥️  Device: cuda:0
🤖 Model: jinaai/jina-clip-v2
```

**Batch Processing:**

```
🖼️ Found 150 image(s) to process

📊 Processing Summary:
   Total Images: 150
   Processed Successfully: 148
   Failed: 2
   Success Rate: 98.7%
   Total Time: 12.45s
   Average Time: 0.083s
   Throughput: 4.2 MB/s
   Device: cuda:0
   Model: jinaai/jina-clip-v2
   Batch Size: 32

✅ All images processed successfully!
📋 Results saved to: results.json
🔢 Embeddings saved to: embeddings.json
```

## 📦 **Usage as Package**

### 🔄 **Single Image Processing**

```python
from src import ImageEmbeddingProcessor, ImageEmbeddingConfig
from pathlib import Path

# Create configuration
config = ImageEmbeddingConfig.from_env_file(Path("config/.env"))

# Create processor
processor = ImageEmbeddingProcessor(config)

# Process single image
result = processor.encode_image(Path("image.jpg"))

# Check results
if result.success:
    print(f"Embedding dimension: {len(result.embedding)}")
    print(f"Embedding preview: {result.embedding[:5]}")
else:
    print(f"Failed: {result.error}")
```

### ⚡ **Batch Processing**

```python
from src import ImageEmbeddingProcessor, ImageEmbeddingConfig, find_image_files
from pathlib import Path

# Setup processor
config = ImageEmbeddingConfig()
config.model_device = "cuda"  # Use GPU
config.model_batch_size = 64  # Large batches

processor = ImageEmbeddingProcessor(config)

# Find all images
image_paths = find_image_files(Path("images/"), recursive=True)

# Process all images
results = processor.encode_images(image_paths)

# Extract successful embeddings
embeddings = []
paths = []

for result in results:
    if result.success:
        embeddings.append(result.embedding)
        paths.append(str(result.image_path))

print(f"Generated {len(embeddings)} embeddings")
```

### 📊 **Working with Embeddings**

```python
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

# Convert to numpy arrays
embedding_matrix = np.array(embeddings)

# Compute similarity matrix
similarity_matrix = cosine_similarity(embedding_matrix)

# Find most similar images to first image
similarities = similarity_matrix[0]
most_similar_idx = np.argsort(similarities)[::-1][1:6]  # Top 5, excluding self

print("Most similar images:")
for idx in most_similar_idx:
    print(f"  {paths[idx]}: {similarities[idx]:.3f}")
```

### 📦 **Installation in ETL Services**

Add to your ETL service's `pyproject.toml`:

```toml
[tool.poetry.dependencies]
oriane-image-embeddings-processor = {path = "../../_shared/processors/image-to-embeddings", develop = true}
```

## 🧪 **Testing Suite**

The processor includes testing capabilities with comprehensive validation.

### 📋 **Test Overview**

| Test Type          | Command                          | Description                      |
| ------------------ | -------------------------------- | -------------------------------- |
| 🧪 **Unit Tests**  | `poetry run pytest tests/`       | Core functionality validation    |
| 🖼️ **Integration** | `python tests/test_processor.py` | End-to-end processing validation |
| ⚡ **Performance** | `python tests/test_batch.py`     | Batch processing benchmarks      |

### 🖼️ **Test Image Collection**

Create test images in `tests/input/`:

```
tests/input/
├── sample1.jpg
├── sample2.png
├── sample3.jpeg
└── corrupted.jpg  # For error handling tests
```

### 📊 **Performance Benchmarks**

```bash
# Test with different batch sizes
python tests/test_performance.py --batch-sizes 1,8,16,32,64

# Compare CPU vs GPU performance
python tests/test_performance.py --devices cpu,cuda

# Test different models
python tests/test_performance.py --models jinaai/jina-clip-v2,openai/clip-vit-base-patch32
```

## 🔧 **Development Commands**

| Command                         | Description          |
| ------------------------------- | -------------------- |
| `poetry install`                | Install dependencies |
| `poetry run pytest`             | Run unit tests       |
| `poetry run black src/ tests/`  | Format code          |
| `poetry run flake8 src/ tests/` | Check code quality   |
| `poetry run mypy src/`          | Type checking        |

## 🏗️ **Architecture**

| Component                      | Description                     | Location           |
| ------------------------------ | ------------------------------- | ------------------ |
| 🖼️ **ImageEmbeddingProcessor** | Core embedding generation       | `src/processor.py` |
| ⚙️ **ImageEmbeddingConfig**    | Environment configuration       | `src/config.py`    |
| 📊 **EmbeddingResult**         | Processing result with metadata | `src/processor.py` |
| 🔍 **find_image_files**        | Image discovery utility         | `src/processor.py` |

## 🎯 **Key Features Summary**

- ✅ **15+ Configuration Options**: Fine-tune model, device, and processing
- ✅ **Multi-Model Support**: CLIP, Jina-CLIP, and custom HuggingFace models
- ✅ **Flexible Output**: JSON, NumPy with comprehensive metadata
- ✅ **GPU Acceleration**: CUDA and MPS with intelligent CPU fallback
- ✅ **Batch Processing**: Configurable batch sizes for optimal throughput
- ✅ **Error Handling**: Graceful handling of corrupted or invalid images
- ✅ **Comprehensive Metrics**: Performance tracking and system monitoring
- ✅ **Clean Architecture**: Independent package with clear API boundaries

## 🔗 **Integration Examples**

### ETL Pipeline Integration

```python
# In your ETL service
from shared.processors.image_to_embeddings import ImageEmbeddingProcessor, ImageEmbeddingConfig

def process_frame_batch(frame_paths: List[Path]) -> List[Dict]:
    config = ImageEmbeddingConfig()
    processor = ImageEmbeddingProcessor(config)

    results = processor.encode_images(frame_paths)

    # Convert to Qdrant points
    points = []
    for result in results:
        if result.success:
            points.append({
                "id": str(uuid4()),
                "vector": result.embedding,
                "payload": {"image_path": str(result.image_path)}
            })

    return points
```

### Similarity Search

```python
def find_similar_images(query_embedding: List[float],
                       stored_embeddings: np.ndarray,
                       paths: List[str],
                       top_k: int = 5) -> List[Tuple[str, float]]:

    similarities = cosine_similarity([query_embedding], stored_embeddings)[0]
    top_indices = np.argsort(similarities)[::-1][:top_k]

    return [(paths[i], similarities[i]) for i in top_indices]
```

