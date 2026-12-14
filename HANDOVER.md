# HANDOVER — RealityCheck 2.0 (Team Infinity Matrix, ZENITH'26 RT-03 / R3)

Read this first, then `ARCHITECTURE.md`, `PROGRESS.md`, `COMPETITION_RULES.md`, `CHANGELOG.md`.

## 1. What this project is
A grounded conversational shopping assistant for the fictional **Saffron Retail Group**. It answers over a fixed 5,000-product catalogue and a store policy, in English and Hinglish. Every claim cites a product ID or policy section, and it never invents a price. Final actions are only `answer`, `clarify`, `refuse`. It must run **offline** during judging.

## 2. Status: Phase 8 COMPLETE (Competition Release v2.0.0 Ready)
| Item | Result |
|---|---|
| Official dev score (unchanged `evaluate.py`, 40 questions) | **1.0000** (supplied baseline: 0.7315) |
| Action accuracy / hallucinated prices | 1.000 / **0** |
| Dev latency mean / p95 (Phase 8 run) | 75.84 / 52.47 ms; warm mean 62.44 / P50 55.25 / P95 97.79 ms; FactGate 0.645 ms; tokens 0 / 0 |
| Official test submission (`submission/R3_predictions.jsonl`) | **150/150** schema valid, **150/150** oracle integrity passed, **0** hallucinated prices, mean/P95 latency 43.93 / 43.58 ms |
| Backend / Frontend automated tests | **63 passed** (`pytest backend/tests`) · **5 passed** (`vitest run`) · Offline same-origin Playwright E2E **passed** |
| Frontend production build (`npm run build`) | `tsc --noEmit` 0 errors · `vite build` 201 ms (served at `http://127.0.0.1:8000/` via FastAPI) |
| Phase 6 150-case generalization (Independent Factual Oracle) | **150/150** (100.00%), **0** hallucinated prices, **0** constraint violations |
| Phase 6 multi-turn robustness | **12/12** conversations (**26/26** turns), reset + 4-thread concurrent OK |
| PriceGuard stress (`n=12`) & Infra/Adversarial (`n=5`) | **12/12** (`0` escaped) & **5/5** |
| Phase 4 & 5 benchmarks | 130/130 decision cases; 28/28 convs (68/68 turns); 21/21 Phase 5 adversarial |
| Phase 2 & 3 regression benchmarks | Retrieval Hit@1 1.0, 0 violations; Intelligence 180/181 (99.45%, IC-144 documented) |
| 12 official files | SHA-256 verified unchanged (list in `COMPETITION_RULES.md`) |

Caveat: dev has only 40 questions and the rules were developed against them plus self-written benchmarks. 1.0000 is not a prediction of the hidden test score. `questions_test.csv` has never been run through the assistant or used for tuning.

## 3. Environment
- Python **3.13.14**, macOS arm64 (Apple silicon). venv at `FULL_CODE/.venv` (git-ignored, ~1.2 GB; recreate with the commands below).
- Pinned dependencies: `FULL_CODE/requirements.txt` (torch 2.15.0, sentence-transformers 6.3.0, faiss-cpu 1.16.1, fastapi 0.168.0, etc.).
- No external credentials or APIs. `.env` is optional (`FULL_CODE/.env.example`).

```bash
cd FULL_CODE
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## 4. Paths (all relative to `FULL_CODE/`)
| What | Path | In git? |
|---|---|---|
| Official data (12-file pack) | `data/` (+ `docs/`, `evaluate.py`, `download_models.py`, `baseline/`, `sample_submission.jsonl`) | **No** for `data/` (pack rule). Others yes. |
| Embedding model (all-MiniLM-L6-v2, Apache-2.0, 384-dim, pinned rev `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`) | `models/all-MiniLM-L6-v2/` | No (87 MB). Re-download: `python download_models.py` (needs internet once) |
| Catalogue/policy SQLite (read-only at runtime) | `storage/realitycheck.db` | No (rebuild) |
| Conversation memory SQLite | `storage/conversations.db` (created at runtime; batch runs use a temp DB) | No |
| Search indexes (FTS5 + FAISS + manifests) | `storage/indexes/` | No (rebuild) |
| Reports | `evaluation/reports/` | Yes |
| Final submission file (not yet produced) | `../submission/R3_predictions.jsonl` | Must be committed when produced |

**Restoring a fresh clone:** the git repo excludes `data/`, `models/`, `.venv/` and the DBs. A backup of the official pack files exists outside the repo at `~/Downloads/R3_handover_backup/official_data_and_db.tgz` (contains `data/`, `docs/`, `evaluate.py`, `download_models.py`, `baseline/`, `sample_submission.jsonl`). If missing, obtain the original ZENITH'26 R3 pack from the organisers. Extract into `FULL_CODE/`.

## 5. Rebuild + run commands (from `FULL_CODE/`, venv active)
```bash
python scripts/prepare_data.py                 # CSV/JSONL -> storage/realitycheck.db (+ validation reports)
python scripts/build_lexicon.py                # catalogue-derived lexicon
python scripts/build_search_indexes.py         # FTS5 + FAISS indexes in storage/indexes/
python scripts/validate_search_indexes.py      # optional integrity check
pytest backend/tests -q                        # expect: 58 passed
# API (docs at /docs)
cd backend && uvicorn app.main:app --port 8000
# Batch predictions in the official format, then the UNCHANGED official scorer
python scripts/generate_predictions.py --questions data/questions_dev.csv \
   --out evaluation/reports/realitycheck_phase4_dev_predictions.jsonl
python evaluate.py --submission evaluation/reports/realitycheck_phase4_dev_predictions.jsonl \
   --truth data/questions_dev_truth.jsonl --data-dir data \
   --out evaluation/reports/realitycheck_phase4_dev_score.json --details
# Independent benchmarks
python evaluation/evaluate_decisions.py        # decision + multi-turn (writes phase4_evaluation.{json,md})
python evaluation/evaluate_retrieval.py        # Phase 2
python evaluation/evaluate_intelligence.py     # Phase 3
```
Notes: `evaluate.py` overwrites `evaluation/reports/score_details.jsonl`; the Phase 1 baseline copy is kept as `baseline_dev_score_details.jsonl`. Run scripts with `FULL_CODE/.venv/bin/python`. Ad-hoc imports need `PYTHONPATH=backend`.

## 6. Key architectural decisions (details in ARCHITECTURE.md)
1. Deterministic, rule-based pipeline; no LLM yet (tokens 0). Same `ShoppingAssistantService` powers API chat and batch predictions.
2. `catalogue.csv` is authoritative; SQLite is read-only at runtime. Conversation state lives in a separate DB.
3. Hard constraints are applied in SQL **before** ranking; embeddings never override exact attributes. Missing ≠ false, blue ≠ navy/teal, cotton ≠ cotton blend, earbuds ≠ earphones.
4. Clarify vs answer is decided by variant fact agreement over the **complete** eligible set, not the top-k.
5. Prices only from `price_inr`. A `PriceValidator` mirrors `evaluate.py`'s rupee-token rule (any currency amount in text must be a price/MRP/discount of a cited product, a policy amount if a policy is cited, or a number in the shopper's own conversation). For comparisons the difference is written **without** a currency symbol.
6. FAISS runs in an isolated subprocess (`retrieval/faiss_worker.py`) for stability on macOS arm64 (200-request stress test passed).
7. Truth isolation: production code must never reference dev truth. A test greps `backend/app` for `expected_action`, `required_facts`, `reference_answer`, `clarify_candidate_ids` (even in comments) and fails if found.

## 7. Known limitations
- Dev is tiny (40 q); hidden test (150 q, 8 multi-turn conversations) mix differs. Expect lower than 1.0 there.
- Answers are template-composed; wording is plain; no LLM paraphrase.
- One Phase 3 synthetic case still fails (180/181).
- First retrieval after process start takes ~2.5 s (model load); steady state ~15–70 ms.
- Hinglish coverage is rule/lexicon-based (≈99 expression patterns); unseen phrasing may fall to clarify/refuse.
- `numeric_parser` now treats `₹N in stock` correctly, but other ambiguous units (e.g. "in", "m", "l") followed by prose remain heuristic.
- No frontend (`FULL_CODE/frontend/` empty). Required for the demo.
- `submission/` is empty; `R3_predictions.jsonl` has NOT been generated. Latency/token-cost report for the demo not written.
- Not a PRIMARY concern but note: `docs/` contains the official pack README renamed `PACK_README.md`; the root `README.md` is ours and has a Phase 4 section.

## 8. Rules for the next agent
- Never edit the 12 official files (checksums in COMPETITION_RULES.md). Re-verify with `shasum -a 256` before finishing any task.
- Never read `data/questions_dev_truth.jsonl` from `backend/app/`. Never tune on `questions_test.csv`; do not add question-specific rules or lookups.
- Fix bugs generally, never by weakening benchmark expectations.
- Do not start Phase 5 work without the user asking. See `PROGRESS.md` for the suggested scope.
- After any logic change run: pytest, `evaluate_decisions.py`, official dev eval, and Phase 2/3 benchmarks.
