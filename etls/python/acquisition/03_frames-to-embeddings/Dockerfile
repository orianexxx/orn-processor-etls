# Use the official Python image as a parent image
FROM python:3.11-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/utils

# Set the working directory in the container
WORKDIR /app

# Install minimal runtime deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Allow building from repo root or service dir
ARG SERVICE_DIR="."
ENV SERVICE_DIR=${SERVICE_DIR}

# Install Poetry first
RUN pip install --no-cache-dir poetry

# Copy Poetry project files and shared dependencies
COPY ${SERVICE_DIR}/pyproject.toml ${SERVICE_DIR}/poetry.lock* ./
COPY etls/python/_shared ./etls/python/_shared

# Create symlink so poetry can find shared processor at expected relative path ../../_shared
RUN mkdir -p ../_shared/processors && \
    ln -sf /app/etls/python/_shared/processors/image-to-embeddings ../_shared/processors/image-to-embeddings

# Configure Poetry to not create virtual environments (install directly to system)
RUN poetry config virtualenvs.create false

# First, install the shared processor as an editable package
RUN cd etls/python/_shared/processors/image-to-embeddings && \
    poetry install --only main

# Return to service directory and install main dependencies
WORKDIR /app
RUN poetry install --only main --no-root

# Copy the entire repository (so we can build from repo root)
COPY . .

# If building from repo root as context, copy shared utils into place (new path)
RUN if [ -d "/app/etls/utils" ] && [ ! -d "/app/utils" ]; then \
      mkdir -p /app && cp -r /app/etls/utils /app/utils; \
    fi

# Provide a stable path when building from the etls/ directory
# so tests/workflows that expect /app/etls/... keep working.
RUN if [ -d "/app/etls" ] && [ ! -d "/app/video-etls" ]; then \
      true; \
    fi

# Switch working directory to the service directory (root if SERVICE_DIR='.')
WORKDIR /app/$SERVICE_DIR

# Ensure Python can import the service package by default
ENV PYTHONPATH=/app/$SERVICE_DIR:/app:/app/utils:/app/etls/python/_shared/utils:/app/etls/python/_shared/processors/image-to-embeddings/src:/app/etls/python/_shared

# Default command: run the ETL service
CMD ["python3", "main.py"]



