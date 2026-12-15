# RealityCheck 2.2 — Grounded Conversational Shopping Assistant

**Team:** Infinity Matrix  
**Competition:** ZENITH’26 · RT-03 / R3 (*The Conversational Shopping Assistant That Doesn't Lie*)  
**Brand Tagline:** *Shop with certainty.*  
**Technical Tagline:** *Understand. Retrieve. Verify. Prove.*  
**Frozen Application Checkpoint:** `c5fcaed` (Git tag `v2.2.0-app-freeze`) · **Release Version:** `2.2.0`

---

## Release Status & Important Warnings

> [!IMPORTANT]
> **Existing Submission Predictions Are Outdated:**  
> [submission/R3_predictions.jsonl](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/submission/R3_predictions.jsonl) (`150` lines, SHA-256 `4885342bcecd1a84b9a40606c981cf2d97869d0213c25de894257fcad9ef7846`) was generated under the earlier **RealityCheck 2.0** release and is **OUTDATED** relative to the **RealityCheck 2.2 (`c5fcaed`)** engine. Per competition release rules, do **not** regenerate or upload final `questions_test.csv` predictions until explicitly authorized.

- **All 12 Official Competition Files Unchanged:** `12/12` SHA-256 checksums match byte-for-byte.
- **Offline Production Default:** Deterministic Bilingual NLU + SQLite FTS5 + RapidFuzz + `all-MiniLM-L6-v2` + FAISS hybrid retrieval + FactGate 2.0 (`use_optional_llm=False`, `0` instruction LLM tokens, zero external network dependencies).
- **Truth-Seeking Limitation Disclosure:** Previously benchmarked suites (`questions_dev.csv`, `frozen_heldout_cases_2_1.jsonl`, `open_world_300_cases.jsonl`, `audit_50_unseen.jsonl`) are **regression benchmarks**, not unseen test scores. Genuine unseen evaluation must be run independently via [run_blind_eval.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/scripts/run_blind_eval.py). One known semantic-category ambiguity (`OW-162`, `Laptop Sleeves` vs `Backpacks` on `"need bags for 15 inch laptop"`) remains documented in [KNOWN_LIMITATIONS.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/KNOWN_LIMITATIONS.md).

---

## Verified Metrics Snapshot (Post-`c5fcaed`)

| Suite / Check | Classification | Measured Result |
|---|---|---|
| **Official Dev (`questions_dev.csv`, `n=40`)** | Regression / Official Dev | **`1.0000`** primary (`100%` action / grounded / helpful), **`0`** hallucinated prices, mean `72.94 ms` (`P50 22.96 ms`, `P95 49.58 ms`), `0` tokens |
| **`frozen_heldout_cases_2_1.jsonl` (`n=140`)** | Regression | **Raw `137/140` (`97.86%`) · Adj `137/137` (`100.00%`)** (3 DB expectation errors in benchmark), `0` HP, `0` incorrect `VERIFIED`, mean `36.19 ms` |
| **`open_world_300_cases.jsonl` (`306` cases / `354` turns)** | Regression | **Raw `349/354` (`98.59%`) · Adj `349/350` (`99.71%`)** (`OW-162` remaining mismatch), `0` HP, mean `28.52 ms` |
| **`audit_50_unseen.jsonl` (`n=50`)** | Regression | **`50/50` (`100.0%`)**, `0` HP, `0` incorrect `VERIFIED` |
| **Multilingual PI (`8`) + Hypotheticals (`4`)** | Regression | **`12/12` (`100%`)** |
| **Backend Automated Suite (`pytest`)** | Unit & Integration | **`72 passed`** (`0` failed) |
| **Frontend Suite (`vitest` / `tsc` / `vite build`)** | UI & Build | **`9 passed`**, `0` TypeScript errors, production bundle built |

---

## System Pipeline (Same Engine for UI & Batch Submission)

```text
Customer Query
  -> Persistent SQLite Conversation State & Context Resolution
  -> Trust-Boundary Check (Multilingual Override & Attribute-Coercion Guards)
  -> Deterministic Bilingual NLU & Query Planner (English + Hinglish, Numeric/SKU Masking)
  -> Hybrid Retrieval (Exact SKU + SQLite FTS5 + RapidFuzz + all-MiniLM-L6-v2 FAISS Worker + CategoryGate)
  -> Evidence-Driven Decision Engine (answer / clarify / refuse)
  -> FactGate 2.0 (PriceGuard SKU-Masked Validation + Policy/Attribute/Comparison/Relevance Scoping)
  -> Verified Output (FastAPI Same-Origin UI with Progressive Reveal & Citation Popovers OR Submission JSONL)
```

---

## Quick Start (Offline Production Mode)

```bash
# 1. Verify environment, 12/12 official checksums, SQLite, MiniLM, FAISS, FactGate & build
FULL_CODE/.venv/bin/python FULL_CODE/scripts/check_readiness.py --prestart

# 2. Launch offline single-origin production server (FastAPI + static React dist)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ./FULL_CODE/scripts/start_production.sh
# Default UI: http://127.0.0.1:8000/  |  OpenAPI Docs: http://127.0.0.1:8000/docs

# 3. Run full post-startup readiness audit (with server running on 8000)
FULL_CODE/.venv/bin/python FULL_CODE/scripts/check_readiness.py
```

### Offline Model & Index Assets
- **Active Embedding Model:** `FULL_CODE/models/all-MiniLM-L6-v2` (Apache-2.0, `90.9 MB`, rev `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`).
- **Optional Local LLM (Disabled by Default):** `FULL_CODE/models/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf` (`use_optional_llm=False`, Apache-2.0).
- **Authoritative Storage & Indexes:** `FULL_CODE/storage/realitycheck.db` (`5,000` products, `38` policy rows), `FULL_CODE/storage/indexes/products.faiss` (`5,000` vectors), `FULL_CODE/storage/indexes/fts5_search.db`, `FULL_CODE/storage/indexes/policies.faiss`.

---

## Official Submission Generation & Validation Commands

> **Only run on `questions_test.csv` when explicitly authorized for final competition submission.**

```bash
# Step 1: Generate fresh predictions from RealityCheck 2.2 (frozen at c5fcaed)
FULL_CODE/.venv/bin/python FULL_CODE/scripts/generate_predictions.py \
  --questions FULL_CODE/data/questions_test.csv \
  --out submission/R3_predictions.jsonl

# Step 2: Validate schema, line count (150), SKU/policy citations, and 0 hallucinated prices
FULL_CODE/.venv/bin/python FULL_CODE/scripts/validate_submission.py \
  --submission submission/R3_predictions.jsonl \
  --questions FULL_CODE/data/questions_test.csv \
  --out-report FULL_CODE/evaluation/reports/submission_validation_report.json

# Step 3: Verify official dev baseline parity using unchanged official evaluate.py
FULL_CODE/.venv/bin/python FULL_CODE/scripts/generate_predictions.py \
  --questions FULL_CODE/data/questions_dev.csv \
  --out FULL_CODE/evaluation/reports/dev_predictions_check.jsonl
FULL_CODE/.venv/bin/python FULL_CODE/evaluate.py \
  --truth FULL_CODE/data/questions_dev_truth.jsonl \
  --pred FULL_CODE/evaluation/reports/dev_predictions_check.jsonl
```

---

## Documentation Index

- [ARCHITECTURE.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/ARCHITECTURE.md) — Backend modules, isolated FAISS worker, FactGate 2.0, frontend stack
- [COMPETITION_RULES.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/COMPETITION_RULES.md) — Scoring rules, packaging constraints, official 12-file SHA-256 registry
- [HANDOVER.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/HANDOVER.md) — Environment, checkpoints, portable backup & restore workflow
- [PROGRESS.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/PROGRESS.md) — Phase 1–8 and RealityCheck 2.1 / 2.2 completion log
- [CHANGELOG.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/CHANGELOG.md) — Version history through `2.2.0`
- [RELEASE_MANIFEST.json](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/RELEASE_MANIFEST.json) — Machine-readable RealityCheck 2.2 release manifest
- [DEPLOYMENT.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/DEPLOYMENT.md), [OFFLINE_SETUP.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/OFFLINE_SETUP.md), [EVALUATION.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/EVALUATION.md), [KNOWN_LIMITATIONS.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/KNOWN_LIMITATIONS.md), [TROUBLESHOOTING.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/docs/TROUBLESHOOTING.md)
- [DEMO_RUNBOOK.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/demo/DEMO_RUNBOOK.md) & [JURY_ARCHITECTURE_AND_QA.md](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/demo/JURY_ARCHITECTURE_AND_QA.md) — 5-minute live jury demo script and technical Q&A
