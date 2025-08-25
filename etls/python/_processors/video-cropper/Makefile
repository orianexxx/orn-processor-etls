# Video Cropper Processor Makefile
PYTHON := python3
POETRY := poetry

.PHONY: help install test test-cpu test-gpu test-verbose test-parallel clean format lint

help:
	@echo "Video Cropper Processor - Available commands:"
	@echo ""
	@echo "📦 Setup:"
	@echo "  make install        - Install dependencies with Poetry"
	@echo "  make setup-config   - Create config/.env from template"
	@echo ""
	@echo "🧪 Testing:"
	@echo "  make test           - Run quick test with GPU (if available)"
	@echo "  make test-cpu       - Run test with CPU-only processing"
	@echo "  make test-gpu       - Run test with GPU processing"
	@echo "  make test-verbose   - Run test with verbose output"
	@echo "  make test-parallel  - Run parallel processing tests (CPU + GPU)"
	@echo "  make pytest         - Run pytest test suite"
	@echo ""
	@echo "🎬 CLI Interface:"
	@echo "  make cli-help       - Show CLI help and examples"
	@echo "  make cli-single     - Process single video with CLI"
	@echo "  make cli-batch      - Process batch videos with CLI (CPU)"
	@echo "  make cli-batch-metrics - Process batch videos with metrics (CPU)"
	@echo "  make cli-gpu        - Process batch videos with CLI (GPU)"
	@echo "  make cli-gpu-metrics - Process batch videos with metrics (GPU)"
	@echo ""
	@echo "🔧 Development:"
	@echo "  make format         - Format code with black"
	@echo "  make lint           - Run linting"
	@echo "  make clean          - Clean output files"

install:
	$(POETRY) install

test:
	$(PYTHON) test_local.py

test-cpu:
	$(PYTHON) tests/test_cpu_parallel.py

test-gpu:
	$(PYTHON) tests/test_gpu_parallel.py

test-verbose:
	$(PYTHON) tests/test_local.py --cpu --verbose

test-parallel: test-cpu test-gpu
	@echo "🎉 Parallel processing tests completed!"
	@echo "📊 Check tests/output/cpu/report.json for CPU metrics"
	@echo "📊 Check tests/output/gpu/metrics.json for GPU metrics"

# CLI commands
cli-help:
	$(PYTHON) src/cli.py --help

cli-single:
	mkdir -p tests/output/cli/
	$(PYTHON) src/cli.py --input tests/input/C4nn_WRI9dM.mp4 --output tests/output/cli/single_output.mp4 --verbose

cli-batch:
	mkdir -p tests/output/cli/
	$(PYTHON) src/cli.py --batch tests/input/ --output tests/output/cli/batch_output/ --cpu-workers 4 --save-metrics tests/output/cli/batch_metrics.json

cli-batch-metrics:
	mkdir -p tests/output/cli/
	$(PYTHON) src/cli.py --batch tests/input/ --output tests/output/cli/batch_metrics/ --cpu-workers 4 --metrics --performance-report

cli-gpu:
	mkdir -p tests/output/cli/
	$(PYTHON) src/cli.py --batch tests/input/ --output tests/output/cli/gpu_output/ --gpu --save-metrics tests/output/cli/gpu_metrics.json

cli-gpu-metrics:
	mkdir -p tests/output/cli/
	$(PYTHON) src/cli.py --batch tests/input/ --output tests/output/cli/gpu_metrics/ --gpu --metrics --performance-report

pytest:
	$(POETRY) run python -m pytest tests/ -v

format:
	$(POETRY) run black src/ tests/

lint:
	$(POETRY) run flake8 src/ tests/
	$(POETRY) run mypy src/

clean:
	rm -rf tests/output/
	rm -rf __pycache__/ src/__pycache__/ tests/__pycache__/
	rm -rf .pytest_cache/
	rm -rf *.egg-info/

.PHONY: setup-config
setup-config:
	@if [ ! -f config/.env ]; then \
		echo "Creating config/.env from .env.sample..."; \
		cp config/.env.sample config/.env; \
		echo "✅ Created config/.env - you can edit it for your settings"; \
	else \
		echo "✅ config/.env already exists"; \
	fi
