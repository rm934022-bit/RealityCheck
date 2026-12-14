# ARCHITECTURE — RealityCheck 2.0

## Stack
Python 3.13.14 · FastAPI/uvicorn · Pydantic v2 / pydantic-settings · SQLite (stdlib sqlite3, FTS5, WAL) · RapidFuzz · NumPy · FAISS (`faiss-cpu`, IndexFlatIP) · sentence-transformers all-MiniLM-L6-v2 (local, offline) · pytest. No LLM, no network at runtime.

## Repository layout
```
RealityCheck/                     (repo root = R3_Grounded_Shopping_Assistant)
├── README.md  HANDOVER.md  ARCHITECTURE.md  PROGRESS.md  COMPETITION_RULES.md  CHANGELOG.md  .gitignore
├── submission/                   (R3_predictions.jsonl goes here; not yet generated)
└── FULL_CODE/
    ├── backend/app/
    │   ├── core/            config.py (Settings, paths), exceptions
    │   ├── database/        SQLite connection/schema/import
    │   ├── schemas/         Pydantic: catalogue, policy, official SubmissionRecord
    │   ├── repositories/    ProductRepository, PolicyRepository, QuestionLoader
    │   ├── services/        data_preparation.py, shopping_assistant.py, evaluation_reports.py (EvalLab)
    │   ├── retrieval/       normalizer, lexicon, entity resolver, category gate, constraints, FTS5, n-gram, FAISS (+faiss_worker subprocess), hybrid RRF fusion, policy retrieval
    │   ├── intelligence/    Phase 3 query planner: intents, bilingual lexicon, attribute registry/mapper, numeric & budget parser, negation, preferences, comparison/superlative, policy intent, context refs, ambiguity, unsupported detection, QueryPlan validator
    │   ├── conversation/    ConversationStateManager (SQLite), context resolver, constraint updates (ADD/REPLACE/REMOVE/KEEP/RESET), topic-switch detector, pending clarification
    │   ├── decision/        VariantFactAgreement, EvidenceSufficiencyAnalyzer, DecisionEngine, policy decisions, reason codes
    │   ├── response/        deterministic builders (product/comparison/policy/clarify/refuse), citations, fact assembler, submission serializer
    │   ├── verification/    Phase 5 FactGate, PriceGuard, PolicyVerifier, VerificationDiagnostics, PreliminaryFactSafetyGate
    │   ├── llm/             OptionalLocalLLMService (Qwen2.5-1.5B-Instruct GGUF, disabled by default)
    │   └── main.py          FastAPI app
    ├── backend/tests/       63 tests
    ├── frontend/            React 19 + TypeScript (strict) + Vite + Tailwind v4 + TanStack Query + Zustand + Recharts + Motion + Fontsource (offline)
    │   └── src/             api/, components/, pages/ (9 routes), store/, lib/, test/
    ├── data/ models/ storage/ (git-ignored)   baseline/ docs/ demo/ evaluation/ scripts/ (start_production.sh, check_readiness.py, validate_submission.py)
    └── main.py serves /api/v1/* + built frontend/dist SPA on http://127.0.0.1:8000/
    └── evaluate.py download_models.py sample_submission.jsonl requirements.txt .env.example
```

## Data flow (one turn; identical for chat API and batch CLI)
```
user query + conversation_id + turn
 -> ConversationStateManager: load prior state (isolated per conversation, ordered turns)
 -> QueryPlanner (Phase 3): normalize -> language -> entities -> category gate -> numbers/budget
      -> requested facts vs hard constraints -> negation/preferences -> comparison/superlative
      -> policy topics -> context references -> ambiguity/unsupported signals -> QueryPlan
 -> StateManager.prepare_turn: topic transition + constraint inheritance -> effective plan
 -> ShoppingAssistantService._execute_retrieval (Phase 2):
      SQL pre-filter of eligible IDs -> hybrid rank (exact, FTS5 BM25, RapidFuzz, n-gram, FAISS; RRF)
      superlatives/comparisons computed over the full eligible set; policy retrieval over 30 subsections
 -> VariantFactAgreementEngine (full candidate set) + EvidenceSufficiencyAnalyzer
 -> DecisionEngine -> action in {answer, clarify, refuse} + DecisionReasonCode
 -> ResponseBuilder (templates) [+ optional LLM wording] -> FactGate (PriceGuard, PolicyVerifier, attributes, constraints, <=10 citations)
 -> SubmissionRecord (official JSON) + VerificationDiagnostics -> state update
```

## Storage
- `storage/realitycheck.db`: tables `products`, `product_attributes` (typed), `policy_sections`, `dataset_metadata` (checksums); foreign keys on; indexes on id/brand/category/sub_category/price/mrp/stock/rating/review_count. Read-only for the API.
- `storage/conversations.db`: per-conversation state, turns, session-token hash (ownership 403), duplicate-turn 409.
- `storage/indexes/`: `fts5_search.db`, `products.faiss`/`policies.faiss` + vectors/mappings/manifests (catalogue checksum, model id/revision, dim, hashes; stale indexes rejected), `lexicon_summary.json`.

## API (prefix `/api/v1`)
Phase 1–2: health, catalogue/product/policy read endpoints, retrieval endpoints. Phase 4: `POST /chat`, `POST /conversations`, `GET|DELETE /conversations/{id}`, `GET /conversations/{id}/messages`, `GET /decision/status`. Phase 5: `GET /verification/status`, `POST /verification/verify`, `GET /llm/status`, `POST /warmup`. Phase 6 (EvalLab): `GET /evaluation/summary`, `GET /evaluation/runs`, `GET /evaluation/runs/{run_id}`, `GET /evaluation/comparison`, `GET /evaluation/failures`.

## Decision rules (summary)
- **answer**: product/policy evidence sufficient; variants agree on requested facts; valid filtered browse; superlative; comparison; supported policy (missing `warranty_months` → no brand warranty, cite 3.1).
- **clarify**: one product referred to, ≥2 matches that differ on the asked fact, unresolved reference, missing comparison criterion, policy outcome needing a customer condition. Cites ≥2 genuine candidates (≤10).
- **refuse**: unsupported category, external retailer/price, order/account/payment actions, unsupported spec or policy, fabrication/prompt-injection requests, no eligible products in a supported category (original constraints never relaxed silently).
- Reason codes: `backend/app/decision/reason_codes.py`.

## Important design constraints
- SQL constraints before ranking; re-verify constraints on hydrated records.
- Typed attribute semantics: missing / null / false / 0 / [] are distinct.
- Context resolution against stored authoritative product IDs in original presentation order.
- Response text must not contain unsupported rupee amounts (see price rule in HANDOVER §6.5).
