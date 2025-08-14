PYTHON := python3
POETRY := poetry
DOCKER := docker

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
	LOG_LEVEL=DEBUG $(PYTHON) main.py --message-limit 1

.PHONY: docker-build
docker-build:
	$(DOCKER) build -f Dockerfile -t orn-etl-video-to-frames-py:latest --build-arg SERVICE_DIR=. ../../..

.PHONY: docker-up
docker-up:
	$(DOCKER) run --rm --network host -w /app/video-etls/image/02_video-to-frames \
	  -e PYTHONPATH="/app/video-etls/image/02_video-to-frames:/app:/app/utils/py" \
	  -v $(PWD)/config:/app/video-etls/image/02_video-to-frames/config:ro \
	  orn-etl-video-to-frames-py:latest python3 main.py

.PHONY: docker-logs
docker-logs:
	$(DOCKER) logs --tail=200 -f oriane-video-to-frames
