# PROGRESS

## Completed
| Phase | Scope | Key results |
|---|---|---|
| 1 | Repo layout, official data ingestion/validation (5,000 products, 10 categories, 91 sub-categories, 51 brands, 158 attribute keys), SQLite with typed attributes, repositories, policy parsing (8 parents, 30 subsections), question loader, official schemas, read-only API, baseline run | Baseline dev score 0.7315 (action acc. 82.5%) |
| 2 | Normalizer, catalogue lexicon (1,213 product-line identities), EntityResolver, category gate, FTS5, char n-gram, typed attribute filters, FAISS + embeddings (MiniLM), hybrid RRF fusion, superlatives, comparisons, policy retrieval | Hit@1 1.0 (18 q), policy Hit@1 1.0, 0 violations |
| 3 | Query intelligence: 16 intents, bilingual (English/Hinglish) lexicon, attribute registry, numeric/budget parsing, negation, preferences, comparison/superlative, policy topics, warranty 3.1 handling, context references, unsupported detection | 180/181 synthetic cases |
| 4 | Conversation memory, context resolution, constraint inheritance, topic switching, pending clarification, variant fact agreement, evidence sufficiency, decision engine, deterministic responses, safety gate, chat API, batch CLI, end-to-end evaluation | **Dev 1.0000**, 0 hallucinated prices, **58 tests pass**, 130/130 decision cases, 28/28 conversations |

## Pending (not started — do only when the user asks)
Suggested Phase 5+ scope:
1. **Robustness on unseen data**: write new adversarial/Hinglish/misspelling/multi-turn cases *not* tuned against; measure per-type failure rates. Never use `questions_test.csv` for tuning.
2. **Final fact gate** (full "FactGate"): re-verify every claim in `answer_text` against the catalogue before release.
3. **Frontend** (`FULL_CODE/frontend/`): chat UI showing answer, citations, action, latency and token usage; conversation reset.
4. **Optional offline LLM** (Qwen2.5-1.5B-Instruct GGUF, Apache-2.0, via `download_models.py`) for wording only. Must not choose facts/actions; report real `tokens_in/out`; declare licences.
5. **Final submission**: run `scripts/generate_predictions.py` on `data/questions_test.csv` → `submission/R3_predictions.jsonl` (150 lines), validate format with `evaluate.py`-compatible checks, commit it.
6. **Packaging**: root README with setup for macOS/Windows/Linux, model download steps, licence declaration, latency/token-cost report; fresh `git clone` zip test as `teamID_R3.zip` (only `README.md`, `submission/`, `FULL_CODE/`, `.gitignore` at top level — move `HANDOVER.md`, `ARCHITECTURE.md`, `PROGRESS.md`, `COMPETITION_RULES.md`, `CHANGELOG.md` into `FULL_CODE/docs/` before zipping).
7. Update `app_version` in `core/config.py` / `.env.example` (still `2.0.0-phase1`).
8. Cross-platform check (Windows/Linux) of FAISS subprocess isolation and paths.

## Remaining known issues
- 1 failing Phase 3 synthetic case (see `evaluation/reports/intelligence_evaluation.md`).
- Heuristic unit/preposition ambiguity in numeric parser.
- Cold-start latency ~2.5 s.
- Git: root layout contains extra `.md` docs; relocate before final zip (item 6).
