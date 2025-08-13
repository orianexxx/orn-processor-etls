# Use the official Python image as a parent image
FROM python:3.11-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Ensure Python can import shared utils when present (will be extended later)
ENV PYTHONPATH=/app:/app/utils/py

# Set the working directory in the container
WORKDIR /app

# Install runtime dependencies only (FFmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Allow building from repo root or service dir
ARG SERVICE_DIR="."
ENV SERVICE_DIR=${SERVICE_DIR}

# Copy Poetry project file and resolve dependencies (no lock file required)
COPY ${SERVICE_DIR}/pyproject.toml .
RUN pip install --no-cache-dir poetry \
    && poetry self add poetry-plugin-export \
    && poetry export -f requirements.txt --without-hashes -o /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

# Copy the entire repository (so we can build from repo root)
COPY . .

# If building from repo root as context, copy shared utils into place
# This is a no-op when not present
RUN if [ -d "/app/video-etls/utils/py" ] && [ ! -d "/app/utils/py" ]; then \
      mkdir -p /app/utils && cp -r /app/video-etls/utils/py /app/utils/py; \
    fi

# Switch working directory to the service directory (root if SERVICE_DIR='.')
WORKDIR /app/$SERVICE_DIR

# Ensure Python can import the service package by default
ENV PYTHONPATH=/app/$SERVICE_DIR:/app:/app/utils/py

# Expose the port the app runs on (if any service endpoint is used)
EXPOSE 8000

# Default command: run the ETL service
CMD ["python3", "main.py"]
