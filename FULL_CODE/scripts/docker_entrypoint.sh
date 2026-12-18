#!/usr/bin/env bash
# RealityCheck — Single-Service Container Entrypoint (FastAPI + Built React UI)
set -euo pipefail

APP_ROOT="/app"
FULL_CODE_DIR="${APP_ROOT}/FULL_CODE"
cd "${FULL_CODE_DIR}"

export PYTHONPATH="${FULL_CODE_DIR}/backend"
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
export TRANSFORMERS_OFFLINE="${TRANSFORMERS_OFFLINE:-1}"
export REALITYCHECK_ENABLE_OPTIONAL_LLM="${REALITYCHECK_ENABLE_OPTIONAL_LLM:-false}"

# Ensure persistent volume directory (e.g., Railway volume at /app/FULL_CODE/persistent) exists
if [ -n "${REALITYCHECK_PERSISTENT_DIR:-}" ]; then
  mkdir -p "${REALITYCHECK_PERSISTENT_DIR}" "${REALITYCHECK_PERSISTENT_DIR}/sandbox"
fi

# Verify official catalogue DB and FTS5/FAISS indexes are intact; build automatically if missing
if [ ! -f "${FULL_CODE_DIR}/storage/realitycheck.db" ]; then
  echo "[RealityCheck] Preparing official SQLite catalogue..."
  python scripts/prepare_data.py
fi

if [ ! -f "${FULL_CODE_DIR}/storage/indexes/fts5_search.db" ] || [ ! -f "${FULL_CODE_DIR}/storage/indexes/products.faiss" ]; then
  echo "[RealityCheck] Building official FTS5 and FAISS indexes..."
  python scripts/build_search_indexes.py
fi

PORT_TO_BIND="${PORT:-8000}"
echo "[RealityCheck] Starting production server on 0.0.0.0:${PORT_TO_BIND} (workers=1, offline=${HF_HUB_OFFLINE})"
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT_TO_BIND}" --proxy-headers --forwarded-allow-ips='*'
