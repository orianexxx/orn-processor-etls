# Simple, light CPU image for video-to-frames ETL
# Build context is the video-etls/ directory (so we can copy shared utils)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Minimal system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

# Copy only what we need into the image (avoid .context/)
# Expecting build context at video-etls/
# Copy source files with explicit includes to avoid stray binary/nulls
# Copy only clean core modules (avoid corrupted files)
COPY image/02_video-to-frames/src/core/scene_frame_clean.py /app/src/core/scene_frame_clean.py
COPY image/02_video-to-frames/src/core/deduplication.py /app/src/core/deduplication.py
COPY image/02_video-to-frames/src/services /app/src/services
COPY image/02_video-to-frames/src/main.py /app/src/main.py
COPY image/02_video-to-frames/config /app/config
COPY image/02_video-to-frames/README.md /app/README.md
# Shared clients (RabbitMQ, S3)
# Copy only the clients package so modules are at /app/clients/*.py
COPY utils/py/clients /app/clients

# Install Poetry and project dependencies
RUN pip install --no-cache-dir poetry \
 && poetry config virtualenvs.create false

# Copy Poetry files and install deps
COPY image/02_video-to-frames/pyproject.toml /app/pyproject.toml
# If you have a lock file, copy it too to improve reproducibility
# COPY image/02_video-to-frames/poetry.lock /app/poetry.lock
RUN poetry install --only main --no-root --no-interaction --no-ansi

# Normalize line endings and scan for null bytes; then byte-compile sources
RUN find /app/src -type f -name "*.py" -exec sed -i 's/\r$//' {} + \
 && python3 - <<'PY'
import pathlib, sys
bad = []
for p in pathlib.Path('/app/src').rglob('*.py'):
    b = p.read_bytes()
    if b'\x00' in b:
        print('NULL byte found in', p)
        bad.append(str(p))
if bad:
    sys.exit(1)
print('No null bytes in sources')
PY
RUN python3 -m py_compile $(find /app/src -type f -name "*.py")
# Default command
CMD ["python3", "src/main.py"]
