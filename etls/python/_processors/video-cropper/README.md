# 🎬 Video Cropper Processor

> **Production-grade independent Python package for intelligent video cropping with parallel processing**

A high-performance, reusable processor that automatically detects and removes black borders from videos using FFmpeg. Features parallel processing with CPU/GPU workers, comprehensive metrics tracking, and intelligent file naming. Designed to be used across multiple ETL pipelines (acquisition, search, etc.).

## 📚 **Technical Specifications**

- **Language**: Python 3.11+
- **Dependencies**: Poetry managed with psutil, python-dotenv
- **Architecture**: Independent package with parallel processing
- **Processing**: CPU/GPU workers with automatic detection
- **Metrics**: Comprehensive performance tracking and reporting
- **Testing**: Unit tests, integration tests, and parallel processing validation
- **Package Structure**: Clean imports with src/ organization

## 📝 **Documentation**

- [**README**](./README.md)
- [**CHANGELOG**](./CHANGELOG.md)
- [**Configuration Reference**](./config/.env.sample)
- [**API Documentation**](./src/__init__.py)

## 🚀 **Features**

- 🎬 **Intelligent Cropping**: Automatic border detection using FFmpeg cropdetect
- ⚡ **Parallel Processing**: Configurable CPU/GPU workers for scalable performance
- 🎮 **GPU Acceleration**: NVIDIA CUDA and OpenCL support with automatic fallback
- 📊 **Comprehensive Metrics**: Detailed performance tracking and JSON reports
- 🏷️ **Smart File Naming**: Automatic naming based on cropping status
- 🧪 **Extensive Testing**: Unit, integration, and parallel processing test suites
- 📦 **Independent Package**: Self-contained with clean dependency management
- 🔧 **Configurable**: 25+ environment variables for fine-tuning

## 🚀 **Quick Start**

### 💾 **Prerequisites**

- [Python 3.11+](https://www.python.org/)
- [Poetry](https://python-poetry.org/)
- [FFmpeg](https://ffmpeg.org/) with optional CUDA/NVENC support

### ✨ **Installation**

```bash
# Install dependencies
poetry install

# Setup configuration
cp config/.env.sample config/.env
```

### ⚡ **Quick Test**

```bash
# Run comprehensive test suite (recommended - includes timing and code quality)
bash test.sh

# Show CLI help and examples
make cli-help

# Process single video with CLI
make cli-single

# Process batch videos with CPU workers and metrics
make cli-batch-metrics

# Process batch videos with GPU acceleration and metrics
make cli-gpu-metrics

# Run specific test suites
make test-parallel  # CPU + GPU parallel tests
make pytest         # Unit tests only
```

## ⚙️ **Configuration**

### 🔧 **Environment Setup**

```bash
cp config/.env.sample config/.env
```

### 🖥️ **Worker Configuration**

Control parallel processing capabilities:

```bash
# =============================================================================
# VIDEO-CROPPER PROCESSOR SETTINGS
# =============================================================================
# Min 1 CPU, max the number of local CPUs to parallelize the video-cropper processor
ORN_CROP_MAX_CPU_WORKERS=1
# If >0 then will look for 'cuda' or 'opencl' framework and will verify the number
# local GPUs before parallelizing video-cropping processor.
ORN_CROP_MAX_GPU_WORKERS=1

# Number of probe points (segments) sampled along the timeline for crop detection.
# Higher = more accurate, slower. Typical: 3–7.
ORN_CROP_PROBES=3

# Seconds analyzed at each probe point for detection. Typical: 1–5s.
ORN_CROP_CLIP_SECS=2

# Extra pixels kept around the detected crop to avoid cutting important edges.
ORN_CROP_SAFE_MARGIN=4

# Hardware acceleration for detection/cropping: 'cuda', 'opencl', or leave empty for CPU.
# Must match available drivers/FFmpeg build.
ORN_CROP_HWACCEL=cuda

# FFmpeg cropdetect arguments in format: limit:round:skip.
# limit → threshold sensitivity; round → width/height rounding; skip → frames to skip.
ORN_CROP_DETECT_ARGS=24:16:0

# FFmpeg encoder used for output. 'h264_nvenc' requires NVIDIA GPU; use 'libx264' for CPU.
ORN_CROP_ENCODER=h264_nvenc

# Encoder preset (nvenc p1–p7). Lower number = faster, higher = slower/better.
# p5 is a balanced default on recent drivers.
ORN_CROP_PRESET=p5

# Encoder tuning. 'hq' favors quality over speed for NVENC; adjust as needed.
ORN_CROP_TUNE=hq

# Constant quality target (CQ for NVENC / CRF-like). Lower = higher quality/larger size.
# Typical range: 18–28.
ORN_CROP_CQ=23

# Minimum crop ratio (0.0–1.0) relative to original frame area that must be removed
# for the crop to be accepted. Example: 0.10 → only commit a crop if it trims ≥10% area.
ORN_CROP_MIN_RATIO=0.10

# Downscale factor applied during detection to speed up cropdetect.
# 1.0 = no downscale; 0.5 halves width/height for detection only (coordinates are re-mapped).
ORN_CROP_DOWNSCALE=0.5

# Explicit ffmpeg binary if not in PATH.
ORN_CROP_FFMPEG_PATH=ffmpeg

# 0=auto; cap threads on mixed CPU/GPU machines.
ORN_CROP_FFMPEG_THREADS=0

# 0=driver default; lower to avoid NVENC session exhaustion.
ORN_CROP_NVENC_SESSION_LIMIT=0

# Normalize FPS; 0=keep source.
ORN_CROP_TARGET_FPS=0

# Output pixel format for broad compatibility.
ORN_CROP_PIXEL_FORMAT=yuv420p

# Scaler used during detection/output (quality vs speed).
ORN_CROP_SCALER=lanczos

# Write moov atom first for fast start of MP4 playback.
ORN_CROP_FASTSTART=true

# Bitrate cap; 0=quality-based (CQ/CRF only).
ORN_CROP_VIDEO_BITRATE=0

# GOP/temporal settings (tune for seekability/latency).
ORN_CROP_GOP_SIZE=240
ORN_CROP_BFRAMES=3

# NVENC lookahead depth; 0=disabled (quality vs latency).
ORN_CROP_LOOKAHEAD=0

# Timeout settings (seconds)
ORN_CROP_DETECT_TIMEOUT=300
ORN_CROP_ENCODE_TIMEOUT=1800

```

## 🔧 **FFMPEG**

By default GPU acceleration is activated (NVIDIA CUDA):

```bash
ORN_CROP_HWACCEL=cuda
```

If fails `cuda` it will try `opencl` (cross-vendor compute language (Intel, AMD, NVIDIA, etc.)).

```bash
ORN_CROP_HWACCEL=opencl
```

If fails, GPU hardware is not available, the it still jumps to CPU:

```bash
ORN_CROP_HWACCEL=
```

Just leave it empty for CPU processing.

## 🎬 **Command Line Interface**

The video-cropper processor includes a comprehensive CLI for easy standalone usage.

### 📋 **CLI Help**

```bash
# Show all available options and examples
python3 src/cli.py --help
```

### 🎯 **Single Video Processing**

```bash
# Basic single video processing
python3 src/cli.py --input video.mp4 --output cropped.mp4

# With CPU workers and verbose output
python3 src/cli.py --input video.mp4 --output cropped.mp4 --cpu-workers 4 --verbose

# With GPU acceleration
python3 src/cli.py --input video.mp4 --output cropped.mp4 --gpu

# Custom quality and encoder settings
python3 src/cli.py --input video.mp4 --output cropped.mp4 --quality 20 --encoder libx264

# Save detailed metrics
python3 src/cli.py --input video.mp4 --output cropped.mp4 --save-metrics results.json
```

### 📁 **Batch Processing**

```bash
# Process all videos in directory with CPU workers
python3 src/cli.py --batch input/ --output output/ --cpu-workers 4

# Process with GPU acceleration and save metrics
python3 src/cli.py --batch input/ --output output/ --gpu --save-metrics batch_metrics.json

# Enable enhanced metrics collection with performance report
python3 src/cli.py --batch input/ --output output/ --cpu-workers 4 --metrics --performance-report

# Custom configuration file
python3 src/cli.py --batch input/ --output output/ --config my_config.env

# Adjust crop detection parameters
python3 src/cli.py --batch input/ --output output/ --probes 5 --min-ratio 0.15
```

### 🔧 **Advanced Options**

```bash
# JSON structured logging
python3 src/cli.py --batch input/ --output output/ --log-format json

# Quiet mode (errors only)
python3 src/cli.py --batch input/ --output output/ --quiet

# Non-recursive directory search
python3 src/cli.py --batch input/ --output output/ --no-recursive
```

### 📊 **CLI Output Examples**

**Single Video Processing:**

```
✅ Successfully processed: video.mp4
📁 Output: cropped.mp4
✂️  Cropped: True
📐 Crop applied: 176x320 at (2,0)
📊 Size change: -15.2%
📋 Metrics saved to: results.json
```

**Batch Processing:**

```
🎬 Found 14 video(s) to process

📊 Processing Summary:
   Total Videos: 14
   Processed Successfully: 14
   Videos Cropped: 2
   Failed: 0
   Total Time: 39.59s
   Average Time: 5.51s
   Peak Memory: 19.12 MB
   Throughput: 1.32 MB/s
   CPU Workers: 2
   GPU Workers: 0

✅ All videos processed successfully!
📋 Metrics saved to: batch_metrics.json
```

## 📦 **Usage as Package**

### 🔄 **Single Video Processing**

```python
from src import VideoCropper, VideoCropperConfig, CropResult
from pathlib import Path
import tempfile

# Create configuration
with tempfile.TemporaryDirectory() as tmp_dir:
    config = VideoCropperConfig.from_env_file(
        env_file=Path("config/.env"),
        tmp_dir=Path(tmp_dir)
    )

    # Create processor
    cropper = VideoCropper(config)

    # Process video
    input_video = Path("input/video.mp4")
    output_video = Path("output/video.mp4")

    result: CropResult = cropper.crop_video(input_video, output_video)

    # Check results
    print(f"Output: {result.output_path}")
    print(f"Was cropped: {result.was_cropped}")
    if result.crop_rect:
        w, h, x, y = result.crop_rect
        print(f"Crop applied: {w}x{h} at ({x},{y})")
```

### ⚡ **Parallel Processing**

```python
from src import ParallelVideoCropper, VideoCropperConfig
from pathlib import Path
import tempfile

# Setup parallel processor
with tempfile.TemporaryDirectory() as tmp_dir:
    config = VideoCropperConfig.from_env_file(
        env_file=Path("config/.env"),
        tmp_dir=Path(tmp_dir)
    )

    # Create parallel processor
    processor = ParallelVideoCropper(config)

    # Process multiple videos
    input_videos = list(Path("input").glob("**/*.mp4"))
    output_dir = Path("output")

    # CPU processing
    cpu_report = processor.process_videos(
        input_videos=input_videos,
        output_dir=output_dir / "cpu",
        use_gpu=False
    )

    # GPU processing (if available)
    gpu_report = processor.process_videos(
        input_videos=input_videos,
        output_dir=output_dir / "gpu",
        use_gpu=True
    )

    # Save detailed reports
    processor.save_report(cpu_report, output_dir / "cpu" / "report.json")
    processor.save_report(gpu_report, output_dir / "gpu" / "metrics.json")

    print(f"CPU: {cpu_report.processed_videos}/{cpu_report.total_videos} videos")
    print(f"GPU: {gpu_report.processed_videos}/{gpu_report.total_videos} videos")
```

### 📦 **Installation in ETL Services**

Add to your ETL service's `pyproject.toml`:

```toml
[tool.poetry.dependencies]
oriane-video-cropper-processor = {path = "../../_shared/processors/video-cropper", develop = true}
```

### 📊 **Smart File Naming**

The processor automatically names output files based on processing results:

- **Cropped videos**: `cropped_VideoName.mp4` (when borders were removed)
- **Non-cropped videos**: `VideoName.mp4` (when no cropping was needed)

## 🧪 **Comprehensive Testing Suite**

The processor includes extensive testing capabilities with real video files and performance benchmarking.

### 📋 **Test Overview**

| Test Type                  | Command              | Output Location     | Description                                            |
| -------------------------- | -------------------- | ------------------- | ------------------------------------------------------ |
| 🎯 **Comprehensive Suite** | `bash test.sh`       | Multiple locations  | **Complete test suite with timing and quality checks** |
| 🖥️ **CPU Parallel**        | `make test-cpu`      | `tests/output/cpu/` | Multi-worker CPU processing with metrics               |
| 🎮 **GPU Parallel**        | `make test-gpu`      | `tests/output/gpu/` | GPU-accelerated processing with fallback               |
| 🧪 **Unit Tests**          | `make pytest`        | Terminal output     | Core functionality validation                          |
| 🔄 **Integration**         | `make test-verbose`  | Terminal output     | End-to-end processing validation                       |
| ⚡ **All Parallel**        | `make test-parallel` | Both directories    | Complete parallel processing suite                     |

### 🎯 **Comprehensive Test Suite**

The `bash test.sh` script provides a complete testing experience from zero to production-ready:

```bash
# Run the comprehensive test suite
bash test.sh
```

**Features:**

- ✅ **Environment Setup**: Automatic virtual environment creation and dependency installation
- ⏱️ **Timing Tracking**: Detailed execution time for each test (hours, minutes, seconds)
- 🎬 **Core Testing**: Unit tests, CPU parallel, GPU parallel, and CLI interface tests
- 🎨 **Code Quality**: Formatting and linting checks with detailed reporting
- 📊 **Metrics Validation**: Ensures metrics collection and performance reporting work correctly
- 🚀 **Production Ready**: Validates the processor works end-to-end

**Sample Output:**

```
🎬 Video Cropper Processor Test Suite
=====================================
✅ FFmpeg is available
✅ Poetry is available
✅ Virtual environment created

🧪 Running Test Suite
======================
✅ PyTest unit tests: PASSED
   All unit tests passed in 3 seconds

✅ CPU parallel processing: PASSED
   Processed 15 videos in 2 minutes and 14 seconds

✅ CLI batch with metrics: PASSED
   Processed 15 videos in 1 minute and 32 seconds, generated: metrics.json performance_report.md

🔍 Code Quality Checks
======================
✅ Code formatting: PASSED
⚠️  Code linting: WARNING (12 style issues - non-critical)

🎉 All tests completed successfully!
```

### 🖥️ **CPU Parallel Processing Test**

Tests multi-threaded CPU processing with comprehensive metrics:

```bash
make test-cpu
```

**Features:**

- ✅ Configurable worker count (up to system CPU cores)
- ✅ libx264 encoder with CPU-optimized settings
- ✅ Memory usage tracking
- ✅ Processing time per video
- ✅ Throughput analysis (MB/s)
- ✅ JSON report generation

**Sample Output:**

```
🖥️  CPU-Only Parallel Video Cropper Test
🎬 Found 14 test videos
🔧 Configuration:
   CPU Workers: 4
   Hardware Acceleration: None
   Encoder: libx264

📊 CPU Processing Summary:
   Total Videos: 14/14
   Videos Cropped: 2/14
   Processing Time: 57.43s
   Throughput: 0.91 MB/s
   Peak Memory: 18.1 MB
```

### 🎮 **GPU Parallel Processing Test**

Tests GPU-accelerated processing with automatic hardware detection:

```bash
make test-gpu
```

**Features:**

- ✅ Automatic NVIDIA GPU detection via nvidia-smi
- ✅ CUDA/NVENC hardware acceleration
- ✅ Intelligent CPU fallback if GPU unavailable
- ✅ GPU-specific encoder settings (h264_nvenc, p5 preset)
- ✅ Comparative performance metrics
- ✅ JSON metrics report

**Sample Output:**

```
🎮 GPU Parallel Video Cropper Test
🎮 GPU detected! Using 1 GPU worker(s)

📊 GPU Processing Summary:
   Total Videos: 14/14
   Videos Cropped: 2/14
   Processing Time: 105.16s
   Throughput: 0.50 MB/s
   GPU Workers Used: 1
```

### 🧪 **Unit Tests (PyTest)**

Validates core processor functionality:

```bash
make pytest
```

**Test Coverage:**

- ✅ FFmpeg availability detection
- ✅ Configuration validation
- ✅ Single video processing
- ✅ Multiple video batch processing
- ✅ Environment file loading
- ✅ CropResult object validation

### 📊 **Detailed Metrics Reports**

Both CPU and GPU tests generate comprehensive JSON reports:

#### **CPU Report** (`tests/output/cpu/report.json`)

```json
{
  "system_info": {
    "platform": "Linux-6.8.0-52-generic-x86_64",
    "cpu_count": 12,
    "memory_total_gb": 31.13,
    "ffmpeg_version": "6.1.1-3ubuntu5"
  },
  "config": {
    "cpu_workers": 4,
    "gpu_workers": 0,
    "use_gpu": false,
    "encoder": "libx264"
  },
  "total_videos": 14,
  "processed_videos": 14,
  "cropped_videos": 2,
  "total_processing_time_seconds": 57.43,
  "peak_memory_usage_mb": 18.1,
  "processing_throughput_mbps": 0.91,
  "video_metrics": [...]
}
```

#### **GPU Metrics** (`tests/output/gpu/metrics.json`)

```json
{
  "system_info": {...},
  "config": {
    "cpu_workers": 2,
    "gpu_workers": 1,
    "use_gpu": true,
    "hwaccel": "cuda",
    "encoder": "h264_nvenc"
  },
  "max_gpu_workers_used": 1,
  "processing_throughput_mbps": 0.50,
  "video_metrics": [...]
}
```

### 🎯 **Test Video Collection**

The test suite includes 15 real video samples:

- **Input**: `tests/input/VideoName.mp4`
- **Variety**: Different resolutions, durations, and border conditions
- **Coverage**: Videos that need cropping vs. videos that don't
- **Formats**: All MP4 with various encodings

### 🔄 **Smart Output Organization**

Test outputs are automatically organized:

```
tests/output/
├── cpu/                    # CPU processing results
│   ├── report.json        # Detailed CPU metrics
│   ├── cropped_*.mp4      # Videos that were cropped
│   └── *.mp4              # Videos that didn't need cropping
└── gpu/                   # GPU processing results
    ├── metrics.json       # Detailed GPU metrics
    ├── cropped_*.mp4      # Videos that were cropped
    └── *.mp4              # Videos that didn't need cropping
```

### ⚡ **Performance Benchmarking**

Compare CPU vs GPU performance:

```bash
make test-parallel
```

This runs both CPU and GPU tests sequentially and provides comparison metrics for:

- Processing speed (videos/second)
- Throughput (MB/s)
- Memory efficiency
- Quality differences (file sizes)
- Worker utilization

### 🔧 **Custom Testing**

For advanced testing scenarios:

```bash
# Test specific video
python tests/test_local.py --input tests/input/VideoID/video.mp4 --cpu --verbose

# Test with custom worker count
ORN_CROP_MAX_CPU_WORKERS=8 python tests/test_cpu_parallel.py

# Force GPU testing
ORN_CROP_MAX_GPU_WORKERS=2 python tests/test_gpu_parallel.py
```

## 📁 **Package Structure**

```
video-cropper/
├── pyproject.toml                    # Poetry configuration with dependencies
├── README.md                         # This comprehensive documentation
├── Makefile                          # Development and testing commands
├── test.sh                          # Automated test runner script
├── config/
│   └── .env.sample                  # Complete configuration template
├── src/                             # Main package source code
│   ├── __init__.py                 # Clean package exports
│   ├── config.py                   # Environment configuration class
│   ├── processor.py                # Core video processing logic
│   └── parallel_processor.py       # Parallel processing with metrics
└── tests/
    ├── input/                      # 14 real test video files
    │   ├── VideoID1/video.mp4     # Organized by video identifier
    │   └── VideoID2/video.mp4     # Various resolutions and conditions
    ├── output/                     # Automatically generated outputs
    │   ├── cpu/                   # CPU processing results + report.json
    │   └── gpu/                   # GPU processing results + metrics.json
    ├── test_processor.py          # Unit tests (pytest)
    ├── test_local.py              # Integration testing script
    ├── test_cpu_parallel.py       # CPU parallel processing tests
    └── test_gpu_parallel.py       # GPU parallel processing tests
```

## 🔧 **Development Commands**

| Command                  | Description                                  |
| ------------------------ | -------------------------------------------- |
| `make help`              | Show all available commands                  |
| `make install`           | Install dependencies with Poetry             |
| **Testing Commands**     |                                              |
| `bash test.sh`           | **Run comprehensive test suite with timing** |
| `make test-cpu`          | Run CPU parallel processing test             |
| `make test-gpu`          | Run GPU parallel processing test             |
| `make test-parallel`     | Run both CPU and GPU tests                   |
| `make pytest`            | Run unit test suite                          |
| **CLI Commands**         |                                              |
| `make cli-help`          | Show CLI help and examples                   |
| `make cli-single`        | Process single video with CLI                |
| `make cli-batch`         | Process batch videos (CPU workers)           |
| `make cli-batch-metrics` | Process batch videos with metrics (CPU)      |
| `make cli-gpu`           | Process batch videos (GPU)                   |
| `make cli-gpu-metrics`   | Process batch videos with metrics (GPU)      |
| **Development**          |                                              |
| `make format`            | Format code with Black                       |
| `make lint`              | Run code quality checks                      |
| `make clean`             | Clean output files and cache                 |

## 🏗️ **Architecture**

| Component                   | Description                          | Location                    |
| --------------------------- | ------------------------------------ | --------------------------- |
| 🎬 **VideoCropper**         | Core single-video processing         | `src/processor.py`          |
| ⚡ **ParallelVideoCropper** | Multi-worker parallel processing     | `src/parallel_processor.py` |
| ⚙️ **VideoCropperConfig**   | Environment configuration management | `src/config.py`             |
| 📊 **CropResult**           | Processing result with metadata      | `src/processor.py`          |
| 📈 **VideoMetrics**         | Individual video processing metrics  | `src/parallel_processor.py` |
| 📋 **ProcessingReport**     | Comprehensive performance report     | `src/parallel_processor.py` |

## 🎯 **Key Features Summary**

- ✅ **25+ Configuration Options**: Fine-tune every aspect of processing
- ✅ **Parallel Processing**: CPU and GPU workers with automatic detection
- ✅ **Smart File Naming**: Automatic naming based on cropping status
- ✅ **Comprehensive Metrics**: Detailed JSON reports with system information
- ✅ **Production Ready**: Error handling, logging, and resource management
- ✅ **Extensive Testing**: 14 real video test suite with benchmarking
- ✅ **Clean Architecture**: Independent package with clear API boundaries
- ✅ **GPU Acceleration**: NVIDIA CUDA/NVENC with intelligent CPU fallback
