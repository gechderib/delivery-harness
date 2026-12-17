FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
RUN uv sync --no-dev --no-install-project
COPY src ./src
RUN uv sync --no-dev
ENV PORT=8000
CMD ["sh", "-c", "uv run --no-dev uvicorn harness.main:app --host 0.0.0.0 --port ${PORT}"]
