# Frames → Embeddings ETL Makefile
PYTHON := python3
PIP := pip3
DOCKER := docker

# Basic targets
.PHONY: help
help:
	@echo "Available targets: install, test, lint, format, clean, docker-build, docker-run, run"

.PHONY: install
install:
	poetry install --no-root

.PHONY: test
test:
	poetry run pytest -q

.PHONY: lint
lint:
	poetry run python -m black --check src tests
	poetry run python -m flake8 src tests || true

.PHONY: format
format:
	poetry run python -m black src tests

.PHONY: clean
clean:
	rm -rf .pytest_cache __pycache__

.PHONY: docker-build
docker-build:
	$(DOCKER) build -f docker/Dockerfile -t oriane/frames-to-embeddings:cpu .

.PHONY: docker-build-gpu
docker-build-gpu:
	$(DOCKER) build -f docker/Dockerfile.gpu -t oriane/frames-to-embeddings:gpu .

.PHONY: docker-run
docker-run:
	$(DOCKER) run --rm -p 8081:8081 --env-file config/.env oriane/frames-to-embeddings:cpu

.PHONY: run
run:
	poetry run python3 src/main.py
