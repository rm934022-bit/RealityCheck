# Deployment Guide — RealityCheck 2.0

## Production Same-Origin Execution
1. From `FULL_CODE/`, validate readiness: `.venv/bin/python scripts/check_readiness.py`
2. Start same-origin production server (serves built React UI at `/` + FastAPI `/api/v1/*`, runs `POST /api/v1/warmup`, handles SIGINT/SIGTERM):
   ```bash
   ./FULL_CODE/scripts/start_production.sh
   ```
3. Open `http://127.0.0.1:8000/` (API OpenAPI docs at `http://127.0.0.1:8000/docs`).

## Rebuild from Source (Fresh Clone + Competition Pack)
1. Place official dataset into `FULL_CODE/data/`.
2. Create venv & install Python deps:
   - macOS/Linux: `cd FULL_CODE && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
   - Windows (PowerShell): `cd FULL_CODE; py -3 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt`
3. Build DB & indexes: `python scripts/prepare_data.py && python scripts/build_lexicon.py && python scripts/build_search_indexes.py`
4. Build frontend: `cd frontend && npm ci && npm run build`
5. Generate official submission: `cd .. && python scripts/generate_predictions.py --questions data/questions_test.csv --out ../submission/R3_predictions.jsonl`
