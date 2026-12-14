# Troubleshooting — RealityCheck 2.0

- **Slow first query (~10s cold warmup):** Lazy loading of `all-MiniLM-L6-v2` and spawning `faiss_worker.py` runs once. Always run `POST /api/v1/warmup` or `./FULL_CODE/scripts/start_production.sh`.
- **`storage/realitycheck.db` or indexes missing:** Restore `FULL_CODE/data/` and run `python scripts/prepare_data.py && python scripts/build_lexicon.py && python scripts/build_search_indexes.py`.
- **Frontend returns 404 at `/`:** Run `cd FULL_CODE/frontend && npm run build` so `FULL_CODE/frontend/dist/index.html` exists for FastAPI static serving.
- **macOS OpenMP crash (`libomp.dylib`):** Do not import `faiss` alongside `torch` in-process; keep subprocess isolation (`faiss_worker.py`) enabled.
- **`check_readiness.py` fails on submission:** Run `python scripts/generate_predictions.py --questions data/questions_test.csv --out ../submission/R3_predictions.jsonl`.
