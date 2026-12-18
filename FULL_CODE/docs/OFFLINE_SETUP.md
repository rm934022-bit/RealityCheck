# Offline Setup & Model Assets — RealityCheck 2.2

**Frozen App Checkpoint:** `c5fcaed`  
**Runtime Network Requirement:** **Zero (`0` external network requests during runtime)**.  
**Installation Requirement:** Initial virtual environment creation (`pip install` / `npm ci`) requires package cache/network once on a clean machine; after setup, `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` operate 100% air-gapped.

---

## 1. Offline Models & Licences

| Asset | Purpose | Licence | Location & Disk Size | Status in Production |
|---|---|---|---|---|
| **`all-MiniLM-L6-v2`** | 384-d semantic product & policy embeddings | Apache-2.0 | `FULL_CODE/models/all-MiniLM-L6-v2` (`90.9 MB` `model.safetensors`, rev `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`) | **Active** (runs inside isolated FAISS subprocess worker) |
| **`Qwen2.5-1.5B-Instruct-GGUF`** (`q4_k_m`) | Optional local instruction LLM | Apache-2.0 | `FULL_CODE/models/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf` (`1.0 GB`) | **Disabled by default** (`use_optional_llm=False`, `0` tokens) |

---

## 2. Offline Databases & Search Indexes
- `FULL_CODE/storage/realitycheck.db` — Authoritative SQLite store (`5,000` products, `38` policy rows / `30` subsections, `catalogue_sha256` checked at startup).
- `FULL_CODE/storage/indexes/products.faiss` — `5,000` vectors (`7.4 MB`, SHA-256 `22c4b0025f964fe1b4a5b999a0f4d467fe415eda726bcd5d3d278d1ff823c0c6`, verified via `corpus_content_sha256` & `sqlite_content_sha256`).
- `FULL_CODE/storage/indexes/fts5_search.db` — SQLite FTS5 lexical index (`4.0 MB`).
- `FULL_CODE/storage/indexes/policies.faiss` — Policy vector index (`45 KB`).

---

## 3. Offline Frontend Assets
All fonts (bundled locally via `@fontsource/*` packages into `FULL_CODE/frontend/dist/assets/*.woff2`), Lucide icons, Vite-bundled React UI (`FULL_CODE/frontend/dist/`), local SVG favicon/manifest in `FULL_CODE/frontend/public/`, and charts (Recharts) are served from the local origin. Confirmed `0` external requests (`google-fonts`, CDNs, etc.) across all 9 routes in offline Chromium verification.

---

## 4. Verification Command

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 RC_OFFLINE_ONLY=1 \
  FULL_CODE/.venv/bin/python FULL_CODE/scripts/check_readiness.py --prestart
```
