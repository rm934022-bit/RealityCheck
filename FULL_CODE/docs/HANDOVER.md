# Project Handover — RealityCheck 2.2

**Team:** Infinity Matrix · **Track:** ZENITH’26 RT-03 / R3 (*The Conversational Shopping Assistant That Doesn't Lie*)  
**Frozen App Commit:** `c5fcaed` (tag `v2.2.0-app-freeze`, branch `realitycheck-2.2-reliability-patch`)  
**Preserved v2.1 Commit:** `852dcd8` (branch `realitycheck-2.1-reliability-upgrade`)

---

## 1. Current Release & Submission State

- **Application Code:** Frozen at `c5fcaed` (`v2.2.0-app-freeze`). Do not modify application logic without creating a post-release branch.
- **Official Competition Files:** All `12/12` files in `FULL_CODE/` match their authoritative SHA-256 checksums byte-for-byte.
- **Submission File Warning:** `submission/R3_predictions.jsonl` (`150` lines, SHA-256 `4885342bcecd1a84b9a40606c981cf2d97869d0213c25de894257fcad9ef7846`) belongs to the **earlier v2.0.0 release** and is **OUTDATED** compared to RealityCheck 2.2 (`c5fcaed`). Do not overwrite or upload it until final submission generation is authorized.

---

## 2. Environment, Paths & Assets

- **OS / Hardware:** macOS ARM64 (`macOS-27.0-arm64-arm-64bit-Mach-O`)
- **Python Environment:** `FULL_CODE/.venv/bin/python` — Python `3.13.14` (`fastapi 0.168.0`, `pydantic 2.14.4`, `torch 2.15.0`, `sentence-transformers 6.3.0`, `faiss-cpu 1.16.1`, `rapidfuzz 3.14.7`, `sqlite 3.50.4`)
- **Node Environment:** Node `v24.20.0`, npm `11.19.0`
- **Database:** `FULL_CODE/storage/realitycheck.db` (`5,000` products, `38` policy records / `30` subsections) and isolated runtime `FULL_CODE/storage/conversations.db`
- **FAISS & FTS5 Indexes:** `FULL_CODE/storage/indexes/` (`products.faiss` `5,000` vectors SHA-256 `22c4b0025f964fe1b4a5b999a0f4d467fe415eda726bcd5d3d278d1ff823c0c6`, `products_vectors.npy`, `fts5_search.db`, `policies.faiss`)
- **Active Embedding Model (Offline):** `FULL_CODE/models/all-MiniLM-L6-v2` (Apache-2.0, `90.9 MB`, rev `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`)
- **Optional Local LLM (Disabled by Default):** `FULL_CODE/models/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf` (`1.0 GB`, Apache-2.0, `use_optional_llm=False`, `0` tokens used in production)
- **Production Frontend Bundle:** `FULL_CODE/frontend/dist/index.html` (served same-origin by FastAPI)

---

## 3. Portable Laptop Transfer & Backup (`../R3_handover_backup/`)

- **RealityCheck 2.2 Portable Archive:** `../R3_handover_backup/RealityCheck_v2.2.0_portable_backup.tgz`
  - Contains clean Git history (`.git`), source code, docs, tests, official dataset (`FULL_CODE/data/`), prebuilt SQLite DB & indexes (`FULL_CODE/storage/realitycheck.db`, `FULL_CODE/storage/indexes/`), offline MiniLM weights (`FULL_CODE/models/all-MiniLM-L6-v2`), and built production frontend (`FULL_CODE/frontend/dist/`).
  - Excludes machine-specific `.venv/`, `node_modules/`, caches, runtime `conversations.db*`, and the optional 1.0 GB Qwen GGUF (disabled by default; copy separately if desired for offline Qwen ablation).
- **Restore & Verify on Another Laptop:**
  ```bash
  mkdir RealityCheck && tar -xzf RealityCheck_v2.2.0_portable_backup.tgz -C RealityCheck
  cd RealityCheck/FULL_CODE
  python3.13 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
  .venv/bin/python scripts/check_readiness.py --prestart
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ./scripts/start_production.sh
  ```

---

## 4. Key Regression vs Blind Evaluation Rules

1. Do **not** present `questions_dev.csv` (`1.0000`), `frozen_heldout_cases_2_1.jsonl` (`137/137` adj), `open_world_300_cases.jsonl` (`349/350` adj, `OW-162` remaining), or `audit_50_unseen.jsonl` (`50/50`) as unseen generalization metrics — treat them strictly as **regression benchmarks**.
2. Use `FULL_CODE/scripts/run_blind_eval.py --input ... --output ...` for genuinely unseen human-authored questions.
3. Re-generate `submission/R3_predictions.jsonl` only when explicitly authorized using `FULL_CODE/scripts/generate_predictions.py` + `FULL_CODE/scripts/validate_submission.py`.
