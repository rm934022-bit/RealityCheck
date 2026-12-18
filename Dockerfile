# =============================================================================
# RealityCheck — Multi-Stage Production Dockerfile (React + FastAPI + MiniLM)
# Single-service deployment target for Railway and local container verification
# =============================================================================

# Stage 1: Build static React 19 + Vite production bundle
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend

COPY FULL_CODE/frontend/package.json FULL_CODE/frontend/package-lock.json ./
RUN npm ci

COPY FULL_CODE/frontend/ ./
RUN npm run build


# Stage 2: Python 3.13 production runtime + baked official DB, indexes & MiniLM
FROM python:3.13-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/FULL_CODE/backend \
    REALITYCHECK_ENV=production \
    REALITYCHECK_ENABLE_OPTIONAL_LLM=false \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Install pinned Python dependencies (prefer CPU-only PyTorch wheel on Linux when available)
COPY FULL_CODE/requirements.txt /app/FULL_CODE/requirements.txt
RUN python -m pip install --upgrade pip \
    && (pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 || true) \
    && pip install -r /app/FULL_CODE/requirements.txt

# Cache ONLY pinned MiniLM weights in an early layer so code changes do not re-download models
COPY FULL_CODE/download_models.py /app/FULL_CODE/download_models.py
RUN HF_HUB_DISABLE_XET=1 python -c "import json, sys; from pathlib import Path; sys.path.insert(0, '/app/FULL_CODE'); from download_models import EMBED_MINILM, fetch; dest = Path('/app/FULL_CODE/models'); fetch(*EMBED_MINILM, dest); (dest / 'all-MiniLM-L6-v2' / 'realitycheck_model_meta.json').write_text(json.dumps({'repo_id': EMBED_MINILM[0], 'revision': EMBED_MINILM[1], 'licence': 'Apache-2.0'}, indent=2) + '\n', encoding='utf-8')"

# Copy application source, official competition pack, evaluation reports, and built UI
COPY README.md FINAL_VALIDATION_REPORT.md RELEASE_MANIFEST.json /app/
COPY submission/ /app/submission/
COPY FULL_CODE/evaluate.py FULL_CODE/sample_submission.jsonl FULL_CODE/.env.example /app/FULL_CODE/
COPY FULL_CODE/baseline/ /app/FULL_CODE/baseline/
COPY FULL_CODE/docs/ /app/FULL_CODE/docs/
COPY FULL_CODE/data/ /app/FULL_CODE/data/
COPY FULL_CODE/evaluation/ /app/FULL_CODE/evaluation/
COPY FULL_CODE/backend/ /app/FULL_CODE/backend/
COPY FULL_CODE/scripts/ /app/FULL_CODE/scripts/
COPY --from=frontend-builder /build/frontend/dist /app/FULL_CODE/frontend/dist

# Prepare immutable official SQLite database, FTS5 BM25 index, and FAISS semantic vectors offline
RUN mkdir -p /app/FULL_CODE/storage /app/FULL_CODE/persistent \
    && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python /app/FULL_CODE/scripts/prepare_data.py \
    && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python /app/FULL_CODE/scripts/build_search_indexes.py \
    && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python /app/FULL_CODE/scripts/validate_search_indexes.py \
    && chmod +x /app/FULL_CODE/scripts/docker_entrypoint.sh /app/FULL_CODE/scripts/start_production.sh

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    REALITYCHECK_PERSISTENT_DIR=/app/FULL_CODE/persistent

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD sh -c 'curl -sf "http://127.0.0.1:${PORT:-8000}/api/v1/health" || exit 1'

ENTRYPOINT ["/app/FULL_CODE/scripts/docker_entrypoint.sh"]
