FROM ghcr.io/astral-sh/uv:0.8.22 AS uv
FROM python:3.12.11-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng libglib2.0-0 libgl1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv UV_PYTHON_DOWNLOADS=never \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    LDI_CONFIG=/config/server.yaml HOME=/tmp PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --locked --no-dev --extra ocr --no-install-project && rm -rf /root/.cache
COPY src ./src
RUN uv sync --locked --no-dev --extra ocr && rm -rf /root/.cache
COPY alembic.ini ./
COPY migrations ./migrations
COPY config ./config
RUN mkdir /state && chown 1000:1000 /state && chmod 700 /state
USER 1000:1000
EXPOSE 8080 8091 8092 8093
CMD ["python", "-m", "ldi.container_runtime"]
