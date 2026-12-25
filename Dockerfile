# ─── AI Gateway — Production Dockerfile ──────────────────────
FROM python:3.11-slim-bookworm

ARG APP_USER=gateway
ARG APP_UID=1000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System deps — ffmpeg for camera snapshots, curl for healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid ${APP_UID} ${APP_USER}

# Python deps (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code
COPY src/        ./src/
COPY static/     ./static/
COPY main.py app.py tables.sql ./

# Drop privileges
RUN chown -R ${APP_USER}:${APP_USER} /app
USER ${APP_USER}

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8000/ping || exit 1

CMD ["python", "app.py"]
