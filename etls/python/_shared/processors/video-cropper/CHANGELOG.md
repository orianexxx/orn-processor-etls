# Changelog

All notable changes to the **Video Cropper Processor** package will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **🎬 Command Line Interface (CLI)**
  - Comprehensive CLI for standalone usage
  - Single video processing with detailed output
  - Batch processing with parallel workers
  - GPU acceleration support via CLI flags
  - Enhanced metrics collection with `--metrics` flag
  - JSON metrics export with `--save-metrics` path argument
  - Performance report generation with `--performance-report`
  - Custom configuration file support
  - Advanced options for fine-tuning
- **🎯 Comprehensive Test Suite (`test.sh`)**
  - Automated environment setup and dependency installation
  - Timing tracking for all tests (hours, minutes, seconds)
  - Complete test coverage: unit tests, parallel processing, CLI interface
  - Code quality checks with formatting and linting validation
  - Production-ready validation from zero to deployment
  - Color-coded output with detailed progress reporting
- **📊 Enhanced Metrics System**
  - System performance monitoring with `psutil` integration
  - Per-video processing metrics with detailed timing breakdown
  - Batch processing statistics with resource usage tracking
  - JSON metrics export and Markdown performance reports
  - Memory usage tracking and peak resource monitoring
- Comprehensive parallel processing capabilities
- GPU acceleration with automatic hardware detection
- Smart file naming based on cropping status
- Extensive test suite with 15 real video samples
- Production-ready error handling and logging

### Changed

- **🏗️ Test Infrastructure**: Updated test.sh to use upgraded Makefile commands
- **📁 Test Structure**: Migrated from `tests/input/*/video.mp4` to `tests/input/*.mp4` structure
- **🎨 Code Quality**: Improved linting and formatting with automatic checks
- **📚 Documentation**: Enhanced README with comprehensive CLI examples and test suite documentation
- **⚙️ Makefile**: Added CLI command shortcuts and organized command categories
- Refactored to independent Python package structure
- Enhanced configuration management with 25+ environment variables

### Fixed

- **🔧 Import Issues**: Resolved CLI import errors with proper path handling
- **📊 Metrics Integration**: Fixed CLI metrics argument naming (`--metrics` flag vs `--save-metrics` path)
- **🧹 Code Cleanup**: Removed unused imports and resolved linting warnings
- **🧪 Test Compatibility**: Updated parallel test scripts for new video file structure
- Memory usage optimization for large video processing
- GPU detection reliability improvements
- Error handling for edge cases in video processing

---

## [0.1.0] - 2025-08-20

### Added

- 🎬 **Core Video Cropper Processor**

  - Intelligent border detection using FFmpeg cropdetect
  - Support for single color borders and gradient borders
  - Configurable detection sensitivity and probe points
  - Safe margin handling to avoid cutting important content

- ⚡ **Parallel Processing Engine**

  - Multi-threaded CPU processing with configurable worker count
  - GPU acceleration with NVIDIA CUDA/NVENC support
  - Automatic hardware detection and intelligent fallback
  - Resource monitoring and performance tracking

- 📊 **Comprehensive Metrics System**

  - Detailed processing reports in JSON format
  - Per-video metrics with timing and resource usage
  - System information collection (CPU, memory, FFmpeg version)
  - Performance analytics (throughput, efficiency metrics)

- 🏷️ **Smart File Naming**

  - Automatic naming based on cropping status
  - `cropped_` prefix for videos that required processing
  - Clean naming for videos that didn't need cropping

- 🧪 **Extensive Testing Suite**

  - 14 real video test samples with various conditions
  - CPU parallel processing tests with metrics
  - GPU parallel processing tests with benchmarking
  - Unit tests with pytest framework
  - Integration tests for end-to-end validation

- 🔧 **Advanced Configuration**

  - 25+ environment variables for fine-tuning
  - Worker configuration (`ORN_CROP_MAX_CPU_WORKERS`, `ORN_CROP_MAX_GPU_WORKERS`)
  - Hardware acceleration settings (`ORN_CROP_HWACCEL`)
  - Encoder and quality settings (`ORN_CROP_ENCODER`, `ORN_CROP_CQ`)
  - Detection parameters (`ORN_CROP_PROBES`, `ORN_CROP_MIN_RATIO`)

- 📦 **Package Architecture**
  - Clean `src/` structure with proper imports
  - Poetry dependency management
  - Independent package design for ETL integration
  - Comprehensive API with clear boundaries

### Technical Specifications

- **Language**: Python 3.11+
- **Dependencies**: Poetry managed with psutil, python-dotenv
- **Architecture**: Independent package with parallel processing
- **Processing**: CPU/GPU workers with automatic detection
- **Metrics**: Comprehensive performance tracking and reporting
- **Testing**: Unit tests, integration tests, and parallel processing validation

### API Components

- `VideoCropper`: Core single-video processing
- `ParallelVideoCropper`: Multi-worker parallel processing
- `VideoCropperConfig`: Environment configuration management
- `CropResult`: Processing result with metadata
- `VideoMetrics`: Individual video processing metrics
- `ProcessingReport`: Comprehensive performance report

### Development Commands

- `make test-cpu`: CPU parallel processing test
- `make test-gpu`: GPU parallel processing test
- `make test-parallel`: Both CPU and GPU tests
- `make pytest`: Unit test suite
- `make test-verbose`: Integration tests with verbose output
- `./test.sh`: Complete automated test suite

### Configuration Highlights

```bash
# Worker Configuration
ORN_CROP_MAX_CPU_WORKERS=1    # Min 1, max system CPU count
ORN_CROP_MAX_GPU_WORKERS=1    # GPU workers (auto-detects NVIDIA GPUs)

# Processing Settings
ORN_CROP_PROBES=3             # Detection probe points
ORN_CROP_MIN_RATIO=0.10       # Minimum crop ratio threshold
ORN_CROP_HWACCEL=cuda         # Hardware acceleration (cuda/opencl/empty)

# Quality Settings
ORN_CROP_ENCODER=h264_nvenc   # Encoder (h264_nvenc/libx264)
ORN_CROP_CQ=23                # Quality target (18-28 range)
ORN_CROP_PRESET=p5            # Encoder preset
```

### Test Results

- **CPU Processing**: 4 workers, 57.43s total, 0.91 MB/s throughput
- **GPU Processing**: 1 worker, 105.16s total, 0.50 MB/s throughput
- **Success Rate**: 14/14 videos processed successfully
- **Cropping Accuracy**: 2/14 videos required cropping
- **Memory Efficiency**: ~18MB peak usage

### Documentation

- Comprehensive README with 535+ lines
- Detailed usage examples for single and parallel processing
- Complete test suite documentation
- Architecture overview and component descriptions
- Development command reference

---

## Version History

### Version 0.1.0

- **Release Date**: 2025-08-20
- **Status**: Initial release
- **Features**: Complete video cropping processor with parallel processing
- **Compatibility**: Python 3.11+, FFmpeg 6.1+, Poetry 1.9+

---

## Contributing

When contributing to this project, please:

1. Follow the existing changelog format
2. Add entries under the appropriate section:

   - **Added** for new features
   - **Changed** for changes in existing functionality
   - **Deprecated** for soon-to-be removed features
   - **Removed** for now removed features
   - **Fixed** for any bug fixes
   - **Security** for vulnerability fixes

3. Use clear, descriptive language
4. Include relevant issue numbers when applicable
5. Update the version number according to semantic versioning

---

## License

This project is part of the Oriane ETL Processor suite.
