#!/usr/bin/env bash
# Unified local full-stack startup script for RealityCheck 2.0 (offline-ready)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FULL_CODE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

cd "${FULL_CODE_DIR}"

echo "[1/3] Starting FastAPI backend on http://127.0.0.1:8000 ..."
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

cleanup() {
  echo "Stopping RealityCheck servers..."
  kill "${BACKEND_PID}" 2>/dev/null || true
}
trap cleanup EXIT

# Wait for backend health
for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:8000/api/v1/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "[2/3] Warming up embedding model & FAISS worker..."
curl -sf -X POST http://127.0.0.1:8000/api/v1/warmup >/dev/null || true

echo "[3/3] Starting Vite frontend on http://127.0.0.1:5173 ..."
cd "${FULL_CODE_DIR}/frontend"
npm run dev
