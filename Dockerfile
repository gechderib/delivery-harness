# One image for every way the harness runs:
#   - Docker Compose on our machine (api and relay services, Postgres beside it)
#   - the Sim Hours sandbox run: a single container, no database server. Sim Hours sets PORT, SIMHOURS_WORKDIR,
#     SIMHOURS_MODEL_*, SIMHOURS_BUDGET_USD and SIMHOURS_GIT_REMOTE; the entrypoint serves the front door on $PORT.
# Everything is installed at build time: nothing is downloaded when the container starts.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev
# UV_OFFLINE / UV_FROZEN: "uv run" (the relay command in Compose) never reaches for the network either.
ENV PORT=8000 PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 UV_OFFLINE=1 UV_FROZEN=1 \
    GIT_TERMINAL_PROMPT=0
EXPOSE 8000
ENTRYPOINT ["python", "-m", "harness.ops.serve"]
