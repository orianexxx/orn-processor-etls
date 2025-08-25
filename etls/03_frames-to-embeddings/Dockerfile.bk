# Stage 1: Build dependencies
FROM nvcr.io/nvidia/tensorrt:25.08-py3 AS builder

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/utils/py

WORKDIR /app

# Install build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && apt-get clean && rm -rf /var/lib/apt/lists/*  # Cleanup for smaller layer

# Allow building from repo root or service dir
ARG SERVICE_DIR="."
ENV SERVICE_DIR=${SERVICE_DIR}

# Copy Poetry project file and resolve dependencies
COPY ${SERVICE_DIR}/pyproject.toml .
RUN pip install --no-cache-dir poetry \
    && poetry self add poetry-plugin-export \
    && poetry export -f requirements.txt --without-hashes -o /tmp/requirements.txt

# Stage 2: Runtime
FROM nvcr.io/nvidia/tensorrt:25.08-py3

# Set environment variables (repeat for runtime stage)
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/utils/py

WORKDIR /app

# Copy installed deps from builder
COPY --from=builder /tmp/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

# Copy the entire repository
COPY . .

# Handle shared utils copy (if building from repo root)
RUN if [ -d "/app/etls/utils/py" ] && [ ! -d "/app/utils/py" ]; then \
      mkdir -p /app/utils && cp -r /app/etls/utils/py /app/utils/py; \
    fi

# Provide stable path (placeholder; can remove if unused)
RUN if [ -d "/app/etls" ] && [ ! -d "/app/video-etls" ]; then \
      true; \
    fi

# Switch to service dir
WORKDIR /app/$SERVICE_DIR

# Run as non-root user for security
RUN useradd -m appuser
USER appuser

# Default command
CMD ["python3", "main.py"]