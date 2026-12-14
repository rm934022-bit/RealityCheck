# RealityCheck 2.0

**Understand. Retrieve. Verify. Prove.**

- **Team:** Team Infinity Matrix
- **Competition:** ZENITH’26
- **Problem Statement:** RT-03 / R3 — *The Conversational Shopping Assistant That Doesn't Lie*
- **Domain:** Grounded Product-Discovery & Policy Assistant for **Saffron Retail Group** (`saffronretail.example`)
- **Current Release:** Phase 3 — Advanced Query Intelligence and Bilingual Understanding (Built on Phase 1 & Phase 2 Foundation)

---

## 1. Problem Overview & Official Competition Requirements

In **RT-03 (R3)**, every factual claim made to a shopper must be strictly grounded in either the fixed 5,000-product **Saffron Retail Group** catalogue (`catalogue.csv`) or the official store policy (`policy.md`).

### Core Functional & Judging Requirements

1. **Three Permitted Final Actions Only:** Every query resolves to `answer`, `clarify`, or `refuse`.
2. **Mandatory Evidence Citations:** Every factual assertion cites authoritative `product_id` values (`SKU-...`) and/or `policy.md` subsection numbers (`"1.2"`, `"3.1"`, `"6.2"`).
3. **Zero Price Hallucinations:** Every quoted rupee figure must come directly from the catalogue (`price_inr`, `mrp_inr`, or `mrp_inr - price_inr`) for a cited product, an explicit policy rupee threshold when citing a policy section, or a budget number stated by the shopper.
4. **Bilingual & Noisy Input Handling:** Support English, Romanized Hindi (Hinglish), Devanagari Hindi numerals/phrases, conversational abbreviations, typos, and space-split CamelCase brand/product-line names.
5. **Exact Attribute & Missing-Information Semantics:**
   - Missing attribute key $\neq$ `false` (except `warranty_months`, which Policy Section `3.1` defines as *no brand warranty* when cited).
   - Missing `rating` (`null` when `review_count == 0`) $\neq$ `0.0` stars.
   - Exact domain matching: `blue` $\neq$ `navy`/`teal`; `cotton` $\neq$ `cotton blend`; `Wireless Earbuds` $\neq$ `Wired Earphones`; `out_of_stock` cannot be ordered while `low_stock` remains orderable (Policy `2.5`).
6. **Multi-Turn Context & Offline Execution:** Preserve conversation constraints across turns, execute 100% offline during judging, report actual `latency_ms`, `tokens_in`, and `tokens_out`, and declare all model/software licences.

### Official Scoring Formula (`evaluate.py`)

$$\text{question\_score} = \text{action\_correct} \times (0.4 + 0.3 \times \text{grounded} + 0.3 \times \text{helpful}) - 3 \times \text{hallucinated\_prices}$$

---

## 2. Current Implementation Status

| Component | Status | Notes |
|---|---|---|
| Official Repository Layout & Dataset Preservation | **Complete (Phase 1)** | All 12 competition files verified byte-for-byte via SHA-256 |
| Catalogue, Policy & Question Validation + SQLite (`storage/realitycheck.db`) | **Complete (Phase 1)** | 5,000 products, 25,143 typed attributes, 38 policy sections, read-only SQLite URIs |
| `QueryNormalizer` & Catalogue-Derived `CatalogueLexicon` | **Complete (Phase 2)** | Unicode/CamelCase decomposition, unit separation (`65W` $\to$ `65 w`), negation preservation, 1,213 product lines |
| `EntityResolver` & Taxonomy `CategoryGate` | **Complete (Phase 2 & 3)** | Exact, decomposed, compact, and `RapidFuzz` entity resolution + 91-subcategory head-noun & out-of-catalogue gating |
| SQLite FTS5 BM25 + `RapidFuzz` + Character 3-Gram Search | **Complete (Phase 2)** | Identity-weighted BM25 (`storage/indexes/fts5_search.db`) with operator sanitization and Python BM25 fallback |
| Offline Local Embedding Provider & Isolated FAISS Worker | **Complete (Phase 2 & 3)** | Cached `all-MiniLM-L6-v2` (384-d, Apache-2.0) + macOS `arm64` subprocess-isolated `faiss_worker.py` eliminating dual-OpenMP `libomp.dylib` conflicts |
| Constraint-Aware Hybrid `ProductRetrievalEngine` & `PolicyRetrievalEngine` | **Complete (Phase 2)** | SQLite eligible-set pre-filtering, Weighted RRF, full variant preservation, deterministic superlatives, pairwise comparisons, policy cross-references |
| Deterministic Bilingual Query Intelligence & `QueryPlanner` | **Complete (Phase 3)** | 16 internal `QueryIntent` types (multi-intent), 158-key `AttributeRegistry`, requested-fact vs filter separation, strict/inclusive budget & dimensional unit parser, exclusions, preferences, alternatives, separated comparisons, 32-topic `PolicyTopicRegistry` (all 30 subsections + Policy `3.1` warranty rule), context-reference diffs, pre/post-retrieval ambiguity analysis, `QueryPlanValidator` |
| FastAPI Read-Only Catalogue, Retrieval & Intelligence Endpoints (`/api/v1/*`) | **Complete (Phase 1–3)** | 7 catalogue/policy endpoints + 3 retrieval endpoints + 3 diagnostic intelligence endpoints (`/intelligence/parse`, `/intelligence/analyze`, `/intelligence/status`) |
| Evaluations & Automated `pytest` Suite | **Complete (Phase 1–3)** | 50/50 tests passing; 181 independent synthetic query-intelligence cases + 7-way retrieval ablation (`0` mandatory constraint violations) |
| Persistent Conversation Store, Final Decision Engine (`answer`/`clarify`/`refuse`) & FactGate | **Planned (Phase 4)** | Not yet implemented |
| Optional Offline Instruct LLM Wording, Final Submission & React Chat UI | **Planned (Phase 5+)** | Not yet implemented |

---

## 3. Repository Structure

```text
RealityCheck/
├── README.md                          # Setup, architecture, retrieval, intelligence & verification guide
├── .gitignore                         # Excludes data/, models/, .venv/, *.db, storage/indexes/; keeps submission/R3_predictions.jsonl
├── submission/                        # Official test predictions target directory
└── FULL_CODE/
    ├── backend/
    │   ├── app/
    │   │   ├── core/                  # Pydantic settings, safe path resolution, structured exceptions
    │   │   ├── database/              # SQLite connection manager & authoritative DDL/indexes
    │   │   ├── schemas/               # Catalogue, policy, question, official submission, and API schemas
    │   │   ├── repositories/          # Parameterized SQLite ProductRepository, PolicyRepository, MetadataRepository
    │   │   ├── services/              # Loaders, validators, dataset profiler, atomic data preparation
    │   │   ├── retrieval/             # Phase 2 Hybrid Retrieval Engine + faiss_worker.py process isolation
    │   │   ├── intelligence/          # Phase 3 Bilingual Query Intelligence (contracts, expression_lexicon,
    │   │   │                          #   language_detector, attribute_registry, numeric_parser, negation_parser,
    │   │   │                          #   preference_parser, attribute_mapper, intent_classifier, comparison_parser,
    │   │   │                          #   superlative_parser, policy_topic_registry, policy_intent_parser,
    │   │   │                          #   context_reference_parser, ambiguity_detector, plan_validator,
    │   │   │                          #   query_planner, intelligence_service)
    │   │   ├── verification/          # Reserved for Phase 4 FactGate response verification
    │   │   └── main.py                # FastAPI application (/api/v1/*)
    │   └── tests/                     # 50 automated Phase 1, Phase 2 & Phase 3 pytest tests
    ├── frontend/                      # Reserved for chat UI
    ├── data/                          # Official competition dataset (gitignored)
    ├── models/                        # Offline cached models (gitignored; e.g. models/all-MiniLM-L6-v2)
    ├── baseline/baseline.py           # Unchanged official baseline
    ├── evaluation/
    │   ├── evaluate_retrieval.py      # Phase 2 retrieval evaluation & 7-way ablation benchmark (dev-only)
    │   ├── evaluate_intelligence.py   # Phase 3 query-intelligence benchmark across 14 metrics
    │   ├── intelligence_cases.jsonl   # 181 independently authored synthetic intelligence cases
    │   └── reports/                   # Dataset profiles, baseline failure analysis, retrieval & intelligence reports
    ├── scripts/
    │   ├── prepare_data.py            # Atomic SQLite database preparation & profiling CLI
    │   ├── build_lexicon.py           # Builds and summarizes catalogue-derived lexicon
    │   ├── build_search_indexes.py    # Builds persistent FTS5 and FAISS product/policy indexes
    │   ├── validate_search_indexes.py # Validates index manifests and measures cold/warm query latency
    │   └── analyze_baseline.py        # Dev-only baseline failure diagnostic CLI
    ├── storage/                       # Local SQLite DB & derived search indexes (gitignored)
    ├── docs/                          # Preserved PACK_README.md & MODELS.md
    ├── evaluate.py                    # Unchanged official R3 scorer
    ├── download_models.py             # Unchanged official offline model downloader
    ├── sample_submission.jsonl        # Official sample submission format reference
    ├── requirements.txt               # Pinned dependencies
    └── .env.example                   # Environment configuration template
```

---

## 4. Environment Setup, OpenMP Isolation & Offline Model Caching

Tested on **Python 3.13.14** (`arm64` macOS; compatible with Python 3.11–3.13 across macOS, Linux, and Windows).

- **macOS `arm64` OpenMP Process Isolation:** Wheel distributions of `torch`, `faiss-cpu`, and `scikit-learn` bundle separate `libomp.dylib` runtimes. Instead of relying on `KMP_DUPLICATE_LIB_OK=TRUE` inside one address space, RealityCheck runs `faiss` C++ index build/load/search operations inside an isolated stdio worker subprocess (`app/retrieval/faiss_worker.py`) on macOS so `faiss` is never imported into the PyTorch embedding process, paired with `threading.RLock()` initialization locks for concurrent multi-thread safety.

### macOS / Linux

```bash
cd FULL_CODE
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
cd FULL_CODE
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Offline Embedding Model Cache (Run Once While Online)

```bash
cd FULL_CODE
python download_models.py --set small
```

*(If `models/all-MiniLM-L6-v2` is absent, RealityCheck automatically operates in explicit `lexical_fuzzy_fallback` mode and reports `semantic_available: false` in diagnostics rather than failing or making external network calls.)*

---

## 5. Data Preparation & Search Index Construction

From `FULL_CODE/` (with `.venv` activated):

```bash
# 1. Validate official dataset and build storage/realitycheck.db
python scripts/prepare_data.py

# 2. Build catalogue-derived lexicon, SQLite FTS5 index, and FAISS product/policy indexes
python scripts/build_lexicon.py
python scripts/build_search_indexes.py

# 3. Validate index manifests, checksums, and cold/warm retrieval latency
python scripts/validate_search_indexes.py
```

---

## 6. Running Evaluations & Official Baseline

From `FULL_CODE/`:

```bash
# Phase 3 query-intelligence benchmark across 181 independent synthetic cases (14 metrics)
python evaluation/evaluate_intelligence.py

# Phase 2 retrieval evaluation & 7-way ablation benchmark (development set diagnostics)
python evaluation/evaluate_retrieval.py

# Unchanged official baseline + unchanged official evaluate.py benchmark
python baseline/baseline.py --questions data/questions_dev.csv --out evaluation/reports/baseline_dev_predictions.jsonl
python evaluate.py --submission evaluation/reports/baseline_dev_predictions.jsonl --truth data/questions_dev_truth.jsonl --data-dir data --out evaluation/reports/baseline_dev_score.json --details
```

*(Note: `evaluate_intelligence.py` and `evaluate_retrieval.py` measure query-planning and retrieval quality; the official competition primary score remains `0.7315` for the unchanged baseline until the Phase 4+ end-to-end conversational decision, generation, and FactGate pipeline is executed through `evaluate.py`.)*

---

## 7. FastAPI Server & Endpoints

Start the server from `FULL_CODE/`:

```bash
PYTHONPATH=backend uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Endpoints

- **System & Catalogue (Phase 1):**
  - `GET /api/v1/health`
  - `GET /api/v1/ready`
  - `GET /api/v1/products`
  - `GET /api/v1/products/{product_id}`
  - `GET /api/v1/categories`
  - `GET /api/v1/policies`
  - `GET /api/v1/policies/{section_id}`
- **Hybrid Retrieval (Phase 2):**
  - `GET /api/v1/retrieval/status` — Lexicon, FTS5, embedding model metadata, and FAISS manifest readiness.
  - `POST /api/v1/retrieval/products` — Hybrid constraint-aware product retrieval (`RetrievalQuery` $\to$ `RetrievalResult`).
  - `POST /api/v1/retrieval/policies` — Subsection-level hybrid policy retrieval with cross-references (`PolicyRetrievalQuery` $\to$ `PolicyRetrievalResult`).
- **Query Intelligence & Diagnostics (Phase 3):**
  - `GET /api/v1/intelligence/status` — Supported internal intents, languages, bilingual pattern count, 158-key `AttributeRegistry` readiness, 32-topic `PolicyTopicRegistry` readiness, and units.
  - `POST /api/v1/intelligence/parse` — Deterministic query parsing & validation (`IntelligenceParseRequest` $\to$ `QueryPlan`).
  - `POST /api/v1/intelligence/analyze` — Executes a validated `QueryPlan` through Phase 2 product & policy retrieval and returns evidence, variant fact-agreement analysis, and separate parsing vs retrieval latency (`IntelligenceAnalyzeResponse`).

---

## 8. Running Automated Tests

From `FULL_CODE/`:

```bash
pytest backend/tests -v
```

---

## 9. Model & Software Licence Declaration

- **Active Offline Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` @ `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` — **Apache-2.0** (384 dimensions, CPU). Optional benchmark model supported: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` @ `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` — **Apache-2.0**.
- **Active Instruct LLM:** None in Phase 3 (`tokens_in = 0`, `tokens_out = 0`).
- **Python Libraries:** `faiss-cpu` (MIT), `torch` (BSD-3-Clause), `sentence-transformers` (Apache-2.0), `transformers` (Apache-2.0), `RapidFuzz` (MIT), `pandas` / `numpy` / `scipy` / `scikit-learn` (BSD-3-Clause), `fastapi` / `pydantic` / `pytest` (MIT).

---

## 10. Known Limitations (Phase 3 Scope)

- Persistent multi-turn conversation state store across full dialogue sessions, final action decisioning (`answer` vs `clarify` vs `refuse`), grounded answer/clarification/refusal text composition, `stated_prices` & `stated_facts` assembly, FactGate release verification, batch submission generation (`submission/R3_predictions.jsonl`), optional offline instruct LLM phrasing, and the React chat frontend belong to Phase 4+.

## Phase 4 status — Decision engine, conversation memory, first end-to-end evaluation

- Modules: `backend/app/conversation/`, `decision/`, `response/`, `verification/`, `services/shopping_assistant.py` (one engine for chat API and batch).
- API: `POST /api/v1/chat`, `POST /api/v1/conversations`, `GET/DELETE /api/v1/conversations/{id}`, `GET /api/v1/conversations/{id}/messages`, `GET /api/v1/decision/status`.
- Batch: `python scripts/generate_predictions.py --questions data/questions_dev.csv --out evaluation/reports/realitycheck_phase4_dev_predictions.jsonl`, then the unchanged `evaluate.py`.
- Benchmarks: `python evaluation/evaluate_decisions.py` (130 decision cases, 28 multi-turn conversations).
- Dev results: primary score 1.0000 (baseline 0.7315), 0 hallucinated prices, 58 pytest tests passing, decision benchmark 130/130, multi-turn 68/68.
- Not yet done (Phase 5+): frontend, LLM phrasing, final test submission, FactGate hardening.

## Phase 6 status — Final evaluation, generalization, robustness & EvalLab API

- Independent Factual Oracle (`evaluation/factual_oracle.py`) + 150-case generalization benchmark (`evaluation/phase6_generalization_cases.jsonl`): **150/150 (100.00%)**, **0** hallucinated prices, **0** constraint violations.
- Multi-turn robustness: **12/12** conversations (**26/26** turns), conversation reset & 4-thread concurrency verified.
- PriceGuard stress (`12/12`, `0` escaped), adversarial & infra recovery (`5/5`), offline readiness verified (`offline_readiness.json`).
- EvalLab read-only API: `GET /api/v1/evaluation/{summary,runs,runs/{run_id},comparison,failures}`.
- Official dev score: **1.0000** (`63/63` pytest tests passing, `0` tokens, `12/12` official file checksums match).

## Phase 7 status — Full-Stack Frontend (`FULL_CODE/frontend/`)

- Stack: React, TypeScript (strict), Vite, Tailwind CSS, TanStack Query, Zustand, Recharts, Motion, Lucide, locally bundled Fontsource fonts (100% offline).
- Routes: `/` (Discover), `/assistant` (Chat + Evidence Inspector), `/catalogue` (5,000 products, server-side pagination), `/product/:id`, `/compare`, `/policies`, `/evaluation` (EvalLab), `/verification` (FactGate Lab), `/system` (System Status + Warmup).
- Startup: `./FULL_CODE/scripts/start_fullstack.sh` (starts FastAPI on `:8000`, runs `/api/v1/warmup`, starts Vite on `:5173`), or `cd FULL_CODE/frontend && npm run build`.
- Verification: `tsc --noEmit` 0 errors, `npm run build` 186 ms, `npm test` (5/5 Vitest), Playwright full-stack E2E passed across 320px–1920px with 0 console errors.

## Phase 8 status — Production release v2.0.0 & Official Submission

- **Production Same-Origin Startup:** `./FULL_CODE/scripts/start_production.sh` (runs `check_readiness.py`, starts FastAPI serving `/api/v1/*` + built React `dist/`, runs `/api/v1/warmup`, serves UI at `http://127.0.0.1:8000/`).
- **Official Submission:** `submission/R3_predictions.jsonl` (150 predictions; schema-valid & audited by `scripts/validate_submission.py` against `realitycheck.db` & `policy.md`, `0` hallucinated prices, `0` invalid citations, `0` LLM tokens).
- **Documentation:** `FULL_CODE/docs/{DEPLOYMENT,OFFLINE_SETUP,EVALUATION,KNOWN_LIMITATIONS,TROUBLESHOOTING}.md` and `FULL_CODE/demo/DEMO_RUNBOOK.md`.
