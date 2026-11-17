FROM ghcr.io/astral-sh/uv:0.13.5 AS uv
FROM python:3.12-slim-bookworm

COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    XDG_CACHE_HOME=/app/var/cache \
    HF_HOME=/app/var/models/huggingface

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN uv sync --locked --no-dev --python /usr/local/bin/python --no-managed-python \
    && uv cache clean

COPY .streamlit/ ./.streamlit/
COPY knowledge-base/documents/ ./knowledge-base/documents/
COPY evaluation/ ./evaluation/
COPY docs/architecture/ ./docs/architecture/
RUN groupadd --gid 1000 smartdesk \
    && useradd --uid 1000 --gid smartdesk --create-home smartdesk \
    && mkdir -p /app/var /app/eval-runs \
    && chown -R smartdesk:smartdesk /app/var /app/eval-runs

USER smartdesk
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]
CMD ["streamlit", "run", "src/smartdesk/ui/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
