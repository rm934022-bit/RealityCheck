# PROGRESS

## Completed
| Phase | Scope | Key results |
|---|---|---|
| 1 | Repo layout, official data ingestion/validation (5,000 products, 10 categories, 91 sub-categories, 51 brands, 158 attribute keys), SQLite with typed attributes, repositories, policy parsing (8 parents, 30 subsections), question loader, official schemas, read-only API, baseline run | Baseline dev score 0.7315 (action acc. 82.5%) |
| 2 | Normalizer, catalogue lexicon (1,213 product-line identities), EntityResolver, category gate, FTS5, char n-gram, typed attribute filters, FAISS + embeddings (MiniLM), hybrid RRF fusion, superlatives, comparisons, policy retrieval | Hit@1 1.0 (18 q), policy Hit@1 1.0, 0 violations |
| 3 | Query intelligence: 16 intents, bilingual (English/Hinglish) lexicon, attribute registry, numeric/budget parsing, negation, preferences, comparison/superlative, policy topics, warranty 3.1 handling, context references, unsupported detection | 180/181 synthetic cases |
| 4 | Conversation memory, context resolution, constraint inheritance, topic switching, pending clarification, variant fact agreement, evidence sufficiency, decision engine, deterministic responses, safety gate, chat API, batch CLI, end-to-end evaluation | Dev 1.0000, 0 hallucinated prices, 58 tests pass, 130/130 decision cases, 28/28 conversations |
| 5 | RealityCheck FactGate (`PriceGuard`, `PolicyVerifier`, attribute/citation/constraint/math checks), verification diagnostics & endpoints (`/verification/*`, `/llm/status`, `/warmup`), optional local LLM layer (disabled by default), adversarial & generalization benchmarks, cold/warm latency analysis | Dev 1.0000, 0 hallucinated prices, 61 tests pass, 12/12 injected + 9/9 natural adversarial, 24/24 generalization cases (29/29 turns), FactGate overhead 0.156 ms |
| 6 | Evaluation audit & IC-144 diagnosis, 150-case generalization benchmark + Independent Factual Oracle, PriceGuard 12-scenario stress test, 12-scenario multi-turn + reset + 4-thread concurrency, adversarial/infra recovery, latency & memory profiling, offline readiness, EvalLab API (`/evaluation/*`) & 7 reports | Dev 1.0000, 0 hallucinated prices, 63 tests pass, 150/150 generalization (0 violations), 12/12 multi-turn (26/26 turns), 12/12 PriceGuard stress (`escaped=0`), 5/5 infra/adversarial |
| 7 | Material-Minimalism React + TypeScript + Vite + Tailwind CSS frontend (`FULL_CODE/frontend/`), locally bundled Fontsource fonts, 9 routes (`/`, `/assistant`, `/catalogue`, `/product/:id`, `/compare`, `/policies`, `/evaluation`, `/verification`, `/system`), Evidence Inspector, EvalLab Recharts, FactGate Lab, `scripts/start_fullstack.sh`, Vitest + Playwright E2E | Dev 1.0000, 0 hallucinated prices, 63 backend + 5 Vitest tests pass, Playwright E2E all passed (0 console errors, 0 horizontal overflow 320–1920px), offline `vite build` 186 ms |
| 8 | Release readiness (`scripts/check_readiness.py`), same-origin FastAPI production SPA serving & `scripts/start_production.sh`, offline full-stack Playwright verification (0 external calls), official `submission/R3_predictions.jsonl` (150 lines) + `validate_submission.py` oracle audit, docs & `demo/DEMO_RUNBOOK.md`, `RELEASE_MANIFEST.json`, staging ZIP (`teamID_R3.zip`) + isolated reproducibility test, local backup + SHA-256 manifest | **Dev 1.0000**, **150/150 submission schema & oracle integrity passed**, **0 hallucinated prices**, **63 backend + 5 frontend tests pass**, offline same-origin E2E passed, **12/12** official checksums |

## Pending (Post-Handover Competition Day Only)
- Rename staging archive `teamID_R3.zip` (in `~/Downloads/R3_handover_backup/`) with the assigned team numeric ID if needed, and upload to the submission portal.

## Remaining known issues
- 1 failing Phase 3 synthetic case (see `evaluation/reports/intelligence_evaluation.md`).
- Heuristic unit/preposition ambiguity in numeric parser.
- Cold-start latency ~2.5 s.
- Git: root layout contains extra `.md` docs; relocate before final zip (item 6).
