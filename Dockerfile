# ---- Building Campuzon COntainer ----
FROM python:3.13-slim AS builder

WORKDIR /app

# Install build dependencies for psycopg2, Pillow, python-magic
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    libjpeg62-turbo-dev \
    zlib1g-dev \
    libmagic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---- Runtime stage ----
FROM python:3.13-slim

WORKDIR /app


RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    libjpeg62-turbo \
    zlib1g \
    libmagic1 \
    curl \
    && rm -rf /var/lib/apt/lists/*


COPY --from=builder /install /usr/local

# Copy application code
COPY . .

# Create non-root user for security
RUN groupadd -r campuzon && useradd -r -g campuzon -d /app -s /sbin/nologin campuzon \
    && mkdir -p /app/logs /app/uploads \
    && chown -R campuzon:campuzon /app

USER campuzon

# Azure App Service uses PORT env var (defaults to 8000)
ENV PORT=8000 \
    FLASK_ENV=production \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE ${PORT}

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:${PORT}/health || exit 1

# Gunicorn with eventlet worker for WebSocket support - I will have to check this later
CMD gunicorn \
    --bind 0.0.0.0:${PORT} \
    --workers 2 \
    --threads 4 \
    --worker-class eventlet \
    --timeout 120 \
    --keep-alive 5 \
    --access-logfile - \
    --error-logfile - \
    --log-level info \
    wsgi:app
