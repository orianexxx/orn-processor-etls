PYTHON := python3
POETRY := poetry
DOCKER := docker

COMPOSE := docker compose -f docker/docker-compose.yml

.PHONY: help
help:
	@echo "video-to-frames - commands:"
	@echo "  make install        - Install deps via Poetry"
	@echo "  make run            - Run locally"
	@echo "  make docker-build   - Build Docker image"
	@echo "  make docker-up      - Start container"
	@echo "  make docker-logs    - Tail container logs"

.PHONY: install
install:
	$(POETRY) install --no-root

.PHONY: run
run:
	LOG_LEVEL=DEBUG $(PYTHON) src/main.py --message-limit 1

.PHONY: docker-build
docker-build:
	$(COMPOSE) build

.PHONY: docker-up
docker-up:
	$(COMPOSE) up -d --build

.PHONY: docker-logs
docker-logs:
	$(DOCKER) logs --tail=200 -f oriane-video-to-frames
