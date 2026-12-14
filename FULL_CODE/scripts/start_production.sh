#!/usr/bin/env bash
# RealityCheck 2.0 — Same-Origin Offline Production Startup Script
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FULL_CODE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${FULL_CODE_DIR}"

PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "${PYTHON_BIN}" ]; then
  if [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
  elif [ -x ".venv/Scripts/python.exe" ]; then
    PYTHON_BIN=".venv/Scripts/python.exe"
  else
    PYTHON_BIN="python3"
  fi
fi

PORT="${REALITYCHECK_PORT:-8000}"
HOST="${REALITYCHECK_HOST:-127.0.0.1}"

echo "[1/5] Checking official files, Python environment, SQLite & FAISS indexes..."
PYTHONPATH=backend "${PYTHON_BIN}" scripts/check_readiness.py --prestart

if [ ! -f "frontend/dist/index.html" ]; then
  echo "[2/5] Building production React frontend..."
  (cd frontend && npm run build)
else
  echo "[2/5] Production React bundle verified at frontend/dist/index.html"
fi

echo "[3/5] Starting FastAPI same-origin production server on http://${HOST}:${PORT} ..."
PYTHONPATH=backend "${PYTHON_BIN}" -m uvicorn app.main:app --host "${HOST}" --port "${PORT}" &
SERVER_PID=$!

cleanup() {
  echo ""
  echo "Gracefully shutting down RealityCheck production server (PID ${SERVER_PID})..."
  kill "${SERVER_PID}" 2>/dev/null || true
  wait "${SERVER_PID}" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

for _ in $(seq 1 40); do
  if curl -sf "http://${HOST}:${PORT}/api/v1/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "[4/5] Running model warm-up (MiniLM + FAISS worker + FactGate)..."
curl -sf -X POST "http://${HOST}:${PORT}/api/v1/warmup" | "${PYTHON_BIN}" -m json.tool

echo "[5/5] RealityCheck 2.0 is ready (offline, same-origin):"
echo "      Application UI : http://${HOST}:${PORT}/"
echo "      API Docs       : http://${HOST}:${PORT}/docs"
echo "      Press Ctrl+C to stop."

wait "${SERVER_PID}"
