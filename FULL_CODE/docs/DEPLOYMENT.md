# Deployment Guide — RealityCheck 2.2

**Frozen App Checkpoint:** `c5fcaed` (tag `v2.2.0-app-freeze`)  
**Serving Model:** Single-origin offline production (FastAPI serving `FULL_CODE/frontend/dist/` + `/api/v1/*`).

---

## 1. Prerequisites
- Python `3.13.14` (`FULL_CODE/.venv`) with pinned backend packages (`fastapi`, `pydantic`, `torch`, `sentence-transformers`, `faiss-cpu`, `rapidfuzz`, `uvicorn`)
- Prebuilt static bundle at `FULL_CODE/frontend/dist/index.html` (rebuild only if touching UI source: `cd FULL_CODE/frontend && npm ci && npm run build`)
- Local offline MiniLM model at `FULL_CODE/models/all-MiniLM-L6-v2`
- Validated SQLite DB (`FULL_CODE/storage/realitycheck.db`) & indexes (`FULL_CODE/storage/indexes/`)

## 2. Production Startup (Same-Origin, Offline)

```bash
# 1. Pre-start readiness audit (validates 12/12 official files, SQLite, MiniLM, FAISS, dist/)
FULL_CODE/.venv/bin/python FULL_CODE/scripts/check_readiness.py --prestart

# 2. Launch offline production server (default http://127.0.0.1:8000)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ./FULL_CODE/scripts/start_production.sh

# Custom port example:
# HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 REALITYCHECK_PORT=8015 ./FULL_CODE/scripts/start_production.sh
```

What `start_production.sh` enforces automatically:
1. Validates Python environment, `12/12` official file checksums, SQLite catalogue (`5,000` products, `38` policy rows), offline MiniLM weights (`90.9 MB`), and FAISS index SHA-256 + corpus content hash via `check_readiness.py --prestart`.
2. Verifies `FULL_CODE/frontend/dist/index.html` (no Vite dev server required at runtime).
3. Starts `uvicorn app.main:app` serving both the React SPA and `/api/v1/*`.
4. Calls `POST /api/v1/warmup` to initialize MiniLM + isolated FAISS worker + FactGate before serving requests.
5. Registers `INT`/`TERM`/`EXIT` traps for graceful subprocess shutdown.

## 3. Health & Readiness Endpoints
- `GET /api/v1/health` — Backend liveness
- `GET /api/v1/ready` — Database product count (`5,000`), policy count (`38`), official `catalogue_sha256`
- `POST /api/v1/warmup` — Warms semantic worker and FactGate
- `GET /api/v1/readiness` — Full runtime subsystem inventory for `SystemStatusPage`

## 4. Authorized Final Submission Generation & Validation
> **Do not overwrite `submission/R3_predictions.jsonl` (currently OUTDATED v2.0.0 predictions) until explicitly authorized by competition rules.**

```bash
FULL_CODE/.venv/bin/python FULL_CODE/scripts/generate_predictions.py \
  --questions FULL_CODE/data/questions_test.csv \
  --out submission/R3_predictions.jsonl

FULL_CODE/.venv/bin/python FULL_CODE/scripts/validate_submission.py \
  --submission submission/R3_predictions.jsonl \
  --questions FULL_CODE/data/questions_test.csv \
  --out-report FULL_CODE/evaluation/reports/submission_validation_report.json
```
