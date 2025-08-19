# Use the official Python image as a parent image
FROM nvidia/cuda:12.2.0-runtime-ubuntu22.04

# Installer Python 3.11 et pip
RUN apt-get update && apt-get install -y python3.11 python3.11-venv python3-pip \
    && update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && rm -rf /var/lib/apt/lists/*

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/utils/py

# Set the working directory in the container
WORKDIR /app

# Install minimal runtime deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Allow building from repo root or service dir
ARG SERVICE_DIR="."
ENV SERVICE_DIR=${SERVICE_DIR}

# Copy Poetry project file and resolve dependencies
COPY ${SERVICE_DIR}/pyproject.toml .
RUN pip install --no-cache-dir poetry \
    && poetry self add poetry-plugin-export \
    && poetry export -f requirements.txt --without-hashes -o /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

# Copy the entire repository (so we can build from repo root)
COPY . .

# If building from repo root as context, copy shared utils into place (new path)
RUN if [ -d "/app/etls/utils/py" ] && [ ! -d "/app/utils/py" ]; then \
      mkdir -p /app/utils && cp -r /app/etls/utils/py /app/utils/py; \
    fi

# Provide a stable path when building from the etls/ directory
# so tests/workflows that expect /app/etls/... keep working.
RUN if [ -d "/app/etls" ] && [ ! -d "/app/video-etls" ]; then \
      true; \
    fi

# Switch working directory to the service directory (root if SERVICE_DIR='.')
WORKDIR /app/$SERVICE_DIR

# Ensure Python can import the service package by default
ENV PYTHONPATH=/app/$SERVICE_DIR:/app:/app/utils/py

# Default command: run the ETL service
CMD ["python3", "main.py"]



