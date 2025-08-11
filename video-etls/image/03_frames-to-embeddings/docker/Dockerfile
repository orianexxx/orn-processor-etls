# CPU image
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System deps
RUN apt-get update -y \
 && apt-get install -y --no-install-recommends build-essential curl python3-venv \
 && rm -rf /var/lib/apt/lists/*

# Install Poetry
ENV POETRY_VERSION=2.1.3 \
    PATH="/root/.local/bin:$PATH"
RUN curl -sSL https://install.python-poetry.org | python3 - \
 && poetry --version

# Copy project files
COPY pyproject.toml README.md /app/
COPY config /app/config
COPY src /app/src

# Install deps via Poetry (no venv inside container for simplicity)
RUN poetry config virtualenvs.create false \
 && poetry install --no-root --no-interaction --no-ansi

EXPOSE 8081

ENV MODEL_DEVICE=cpu
CMD ["python3", "-m", "src.main"]
