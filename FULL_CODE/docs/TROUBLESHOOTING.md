# Troubleshooting Guide — RealityCheck 2.2

1. **Port `8000` already in use:**
   Launch on an alternate port: `REALITYCHECK_PORT=8015 ./FULL_CODE/scripts/start_production.sh`.
2. **UI shows "Service Unavailable" instead of products or reports:**
   Ensure FastAPI is running and `/api/v1/ready` returns `200`. RealityCheck 2.2 intentionally avoids mock fallback data and surfaces genuine unavailable states when the backend stops.
3. **Stale index hash error after modifying an isolated DB copy:**
   `products_manifest.json` tracks deterministic SHA-256 content hashes (`corpus_content_sha256` and `sqlite_content_sha256`), not just row count. Rebuild indexes with `FULL_CODE/.venv/bin/python FULL_CODE/scripts/build_search_indexes.py`.
4. **Clearing local interactive chat history before a jury demo:**
   Either click New Conversation / Reset inside `/assistant` or stop the server and remove `FULL_CODE/storage/conversations.db` (it auto-recreates cleanly on startup without touching `realitycheck.db`).
5. **Slow first query after cold start:**
   Always run `start_production.sh` (which hits `POST /api/v1/warmup` before printing Ready) or trigger warmup once; warm requests typically complete in `~23–75 ms`.
6. **`check_readiness.py` without `--prestart` fails on port `8000`:**
   Run `--prestart` before booting the server (`check_readiness.py --prestart`), or pass an already-running server URL / default `127.0.0.1:8000`.
