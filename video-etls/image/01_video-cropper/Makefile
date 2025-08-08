# Video Cropper ETL Service Makefile

# Variables
PYTHON := python3
PIP := pip3
DOCKER := docker
KUBECTL := kubectl
PROJECT_NAME := video-cropper-etl
DOCKER_IMAGE := oriane/video-cropper:latest
K8S_NAMESPACE := video-processing

# Colors for output
RED := \033[0;31m
GREEN := \033[0;32m
YELLOW := \033[1;33m
NC := \033[0m # No Color

.PHONY: help
help:
	@echo "$(GREEN)Video Cropper ETL Service - Available Commands:$(NC)"
	@echo ""
	@echo "$(YELLOW)Development:$(NC)"
	@echo "  make install         - Install dependencies"
	@echo "  make install-dev     - Install development dependencies"
	@echo "  make test           - Run tests"
	@echo "  make coverage       - Run tests with coverage"
	@echo "  make lint           - Run linting checks"
	@echo "  make format         - Format code with black"
	@echo "  make clean          - Clean up temporary files"
	@echo "  make poetry-install - Install deps with Poetry"
	@echo "  make poetry-export  - Export lock to requirements/*.txt"
	@echo ""
	@echo "$(YELLOW)Docker:$(NC)"
	@echo "  make docker-build   - Build Docker image"
	@echo "  make docker-run     - Run Docker container locally"
	@echo "  make docker-push    - Push Docker image to registry"
	@echo ""
	@echo "$(YELLOW)Kubernetes:$(NC)"
	@echo "  make k8s-deploy     - Deploy to Kubernetes"
	@echo "  make k8s-delete     - Delete from Kubernetes"
	@echo "  make k8s-logs       - View pod logs"
	@echo "  make k8s-status     - Check deployment status"
	@echo ""
	@echo "$(YELLOW)Service:$(NC)"
	@echo "  make run            - Run service locally"
	@echo "  make run-job        - Run as job (process 10 messages)"
	@echo ""

# Development targets
.PHONY: install
install:
	@echo "$(GREEN)Installing base dependencies...$(NC)"
	$(PIP) install -r requirements/base.txt

.PHONY: install-dev
install-dev:
	@echo "$(GREEN)Installing development dependencies...$(NC)"
	$(PIP) install -r requirements/dev.txt

.PHONY: install-prod
install-prod:
	@echo "$(GREEN)Installing production dependencies...$(NC)"
	$(PIP) install -r requirements/prod.txt

.PHONY: test
test:
	@echo "$(GREEN)Running tests...$(NC)"
	$(PYTHON) -m pytest tests/ -v

.PHONY: coverage
coverage:
	@echo "$(GREEN)Running tests with coverage...$(NC)"
	$(PYTHON) -m pytest tests/ --cov=src --cov-report=html --cov-report=term

.PHONY: lint
lint:
	@echo "$(GREEN)Running linting checks...$(NC)"
	$(PYTHON) -m flake8 src/ tests/
	$(PYTHON) -m mypy src/
	$(PYTHON) -m pylint src/

.PHONY: format
format:
	@echo "$(GREEN)Formatting code...$(NC)"
	$(PYTHON) -m black src/ tests/
	$(PYTHON) -m isort src/ tests/

.PHONY: clean
clean:
	@echo "$(GREEN)Cleaning up...$(NC)"
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type f -name "*.coverage" -delete
	rm -rf .pytest_cache/
	rm -rf htmlcov/
	rm -rf dist/
	rm -rf build/
	rm -rf *.egg-info

# Docker targets
.PHONY: docker-build
docker-build:
	@echo "$(GREEN)Building Docker image...$(NC)"
	$(DOCKER) build -f docker/Dockerfile -t $(DOCKER_IMAGE) .

.PHONY: docker-run
docker-run:
	@echo "$(GREEN)Running Docker container...$(NC)"
	$(DOCKER) run --rm \
		--env-file config/.env \
		-v $(PWD)/temp:/tmp \
		$(DOCKER_IMAGE)

.PHONY: docker-push
docker-push:
	@echo "$(GREEN)Pushing Docker image to registry...$(NC)"
	$(DOCKER) push $(DOCKER_IMAGE)

# Kubernetes targets
.PHONY: k8s-deploy
k8s-deploy:
	@echo "$(GREEN)Deploying to Kubernetes...$(NC)"
	$(KUBECTL) apply -f k8s/namespace.yaml
	$(KUBECTL) apply -f k8s/configmap.yaml -n $(K8S_NAMESPACE)
	$(KUBECTL) apply -f k8s/secret.yaml -n $(K8S_NAMESPACE)
	$(KUBECTL) apply -f k8s/job.yaml -n $(K8S_NAMESPACE)

.PHONY: k8s-delete
k8s-delete:
	@echo "$(YELLOW)Deleting from Kubernetes...$(NC)"
	$(KUBECTL) delete -f k8s/job.yaml -n $(K8S_NAMESPACE) --ignore-not-found
	$(KUBECTL) delete -f k8s/secret.yaml -n $(K8S_NAMESPACE) --ignore-not-found
	$(KUBECTL) delete -f k8s/configmap.yaml -n $(K8S_NAMESPACE) --ignore-not-found

.PHONY: k8s-logs
k8s-logs:
	@echo "$(GREEN)Viewing pod logs...$(NC)"
	$(KUBECTL) logs -n $(K8S_NAMESPACE) -l app=video-cropper --tail=100 -f

.PHONY: k8s-status
k8s-status:
	@echo "$(GREEN)Checking deployment status...$(NC)"
	$(KUBECTL) get all -n $(K8S_NAMESPACE) -l app=video-cropper

# Service targets
.PHONY: run
run:
	@echo "$(GREEN)Running service locally...$(NC)"
	$(PYTHON) src/main.py --config config/.env

.PHONY: run-job
run-job:
	@echo "$(GREEN)Running as job (10 messages)...$(NC)"
	$(PYTHON) src/main.py --config config/.env --message-limit 10

.PHONY: run-debug
run-debug:
	@echo "$(GREEN)Running service in debug mode...$(NC)"
	$(PYTHON) src/main.py --config config/.env --log-level DEBUG

# Setup targets
.PHONY: setup
setup: install-dev
	@echo "$(GREEN)Setting up development environment...$(NC)"
	pre-commit install || true

# Poetry targets
.PHONY: poetry-install
poetry-install:
	@echo "$(GREEN)Installing Poetry and project deps...$(NC)"
	curl -sSL https://install.python-poetry.org | python3 -
	~/.local/bin/poetry install --no-root

.PHONY: poetry-export
poetry-export:
	@echo "$(GREEN)Exporting Poetry lock to requirements/*.txt...$(NC)"
	~/.local/bin/poetry export -f requirements.txt --without-hashes -o requirements/base.txt
	~/.local/bin/poetry export -f requirements.txt --without-hashes -o requirements/prod.txt

.PHONY: check
check: lint test
	@echo "$(GREEN)All checks passed!$(NC)"

# Version management
.PHONY: version
version:
	@echo "$(GREEN)Current version:$(NC)"
	@grep version setup.py | head -1 | cut -d'"' -f2

.PHONY: bump-patch
bump-patch:
	@echo "$(YELLOW)Bumping patch version...$(NC)"
	@# This would need a version bumping tool like bump2version

.PHONY: bump-minor
bump-minor:
	@echo "$(YELLOW)Bumping minor version...$(NC)"
	@# This would need a version bumping tool like bump2version

.PHONY: bump-major
bump-major:
	@echo "$(YELLOW)Bumping major version...$(NC)"
	@# This would need a version bumping tool like bump2version
