# Image Embeddings Processor - Development Commands

.PHONY: help install test cli-help cli-test clean format lint

help:
	@echo "🖼️ Image Embeddings Processor - Available Commands:"
	@echo ""
	@echo "📦 Setup Commands:"
	@echo "  make install          Install dependencies with Poetry"
	@echo ""
	@echo "🧪 Testing Commands:"
	@echo "  make test             Run all tests"
	@echo "  make test-quick       Run quick processor test"
	@echo "  make pytest           Run pytest unit tests"
	@echo ""
	@echo "🎬 CLI Commands:"
	@echo "  make cli-help         Show CLI help and examples"
	@echo "  make cli-test         Test CLI with sample image"
	@echo ""
	@echo "🔧 Development Commands:"
	@echo "  make format           Format code with Black"
	@echo "  make lint             Run code quality checks"
	@echo "  make clean            Clean cache and temporary files"

install:
	@echo "📦 Installing dependencies with Poetry..."
	poetry install

test: pytest test-quick
	@echo "✅ All tests completed"

test-quick:
	@echo "🧪 Running quick processor test..."
	cd tests && python test_processor.py

pytest:
	@echo "🧪 Running pytest unit tests..."
	poetry run pytest tests/ -v

cli-help:
	@echo "🎬 Showing CLI help..."
	poetry run python src/cli.py --help

cli-test:
	@echo "🖼️ Testing CLI with generated sample..."
	@mkdir -p tests/input
	@poetry run python -c "from PIL import Image; img = Image.new('RGB', (224, 224), (255, 0, 0)); img.save('tests/input/sample.jpg')"
	poetry run python src/cli.py --input tests/input/sample.jpg --verbose

format:
	@echo "🎨 Formatting code with Black..."
	poetry run black src/ tests/

lint:
	@echo "🔍 Running code quality checks..."
	poetry run flake8 src/ tests/ --max-line-length=88 --extend-ignore=E203,W503

clean:
	@echo "🧹 Cleaning cache and temporary files..."
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf tests/input/sample.jpg 2>/dev/null || true

