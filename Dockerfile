# ── Stage 1: dependency builder ───────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# System deps for psycopg binary + sentence-transformers
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: model bundler ────────────────────────────────────────────────────
# Downloads sentence-transformer weights at BUILD TIME so the runtime image
# has zero outbound dependency on HuggingFace Hub.  Safe for air-gapped and
# on-prem deployments.  Pass --build-arg EMBEDDING_MODEL=<name> to override.
# Set SKIP_MODEL_DOWNLOAD=1 to skip (e.g. in fast CI builds).
FROM python:3.12-slim AS model-bundler

WORKDIR /models

COPY --from=builder /install /usr/local

ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ARG SKIP_MODEL_DOWNLOAD=0

RUN if [ "$SKIP_MODEL_DOWNLOAD" = "0" ]; then \
        python -c "\
from sentence_transformers import SentenceTransformer; \
model = SentenceTransformer('${EMBEDDING_MODEL}', cache_folder='/models'); \
print('Model downloaded:', '${EMBEDDING_MODEL}')"; \
    else \
        echo 'SKIP_MODEL_DOWNLOAD=1 — skipping model download'; \
    fi


# ── Stage 3: runtime image ────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Runtime system deps only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy bundled model weights from model-bundler stage
# TRANSFORMERS_CACHE / SENTENCE_TRANSFORMERS_HOME both point here so the
# embedding service finds the model without any network access.
COPY --from=model-bundler /models /app/models

# Copy application source
COPY . .

# Non-root user for security
RUN useradd --no-create-home --shell /bin/false appuser \
    && chown -R appuser:appuser /app
USER appuser

# Point both HuggingFace and sentence-transformers caches to the bundled path.
# When EMBEDDING_OFFLINE=true the embedding service will load from here
# without any outbound calls — required for air-gap deployments.
ENV TRANSFORMERS_CACHE=/app/models \
    SENTENCE_TRANSFORMERS_HOME=/app/models \
    HF_DATASETS_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

# Expose API and dashboard ports
EXPOSE 8000 8501

# Default: run the FastAPI server
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
