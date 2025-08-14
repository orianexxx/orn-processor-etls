# Use the official Python image as a parent image
FROM python:3.11-slim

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

# If building from repo root as context, copy shared utils into place
RUN if [ -d "/app/video-etls/utils/py" ] && [ ! -d "/app/utils/py" ]; then \
      mkdir -p /app/utils && cp -r /app/video-etls/utils/py /app/utils/py; \
    fi

# Provide a stable path when building from the video-etls/ directory
# so tests/workflows that expect /app/video-etls/... keep working.
RUN if [ -d "/app/image" ] && [ ! -d "/app/video-etls" ]; then \
      mkdir -p /app/video-etls && ln -s /app/image /app/video-etls/image; \
    fi

# Switch working directory to the service directory (root if SERVICE_DIR='.')
WORKDIR /app/$SERVICE_DIR

# Ensure Python can import the service package by default
ENV PYTHONPATH=/app/$SERVICE_DIR:/app:/app/utils/py

# Default command: run the ETL service
CMD ["python3", "main.py"]



