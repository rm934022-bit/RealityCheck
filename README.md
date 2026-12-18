# RealityCheck — Grounded Conversational Shopping Assistant

**Team:** Infinity Matrix  
**Competition:** ZENITH’26 · Problem Statement RT-03 / R3 (*The Conversational Shopping Assistant That Doesn't Lie*)  
**Tagline:** *Shop with certainty.* · *Understand. Retrieve. Verify. Prove.*

---

## 1. Project & Team Details

- **Project Name:** RealityCheck
- **Team:** Team Infinity Matrix
- **Authoritative Storefront:** Fictional **Saffron Retail Group** (`5,000` catalogue products across `10` categories, `91` subcategories, `51` brands, and `158` distinct attribute keys; `38` policy records covering `30` policy subsections)
- **Active Production Mode:** Deterministic bilingual NLP, SQLite FTS5 + RapidFuzz + `all-MiniLM-L6-v2` FAISS hybrid retrieval, and FactGate 2.0 (`enable_optional_llm=False`, `0` instruction LLM tokens)

> [!IMPORTANT]
> **Competition Submission Status (`ZE26R01_R3`):**  
> [submission/R3_predictions.jsonl](submission/R3_predictions.jsonl) (`150` lines, SHA-256 `746a420d142d71f212f9922278c3d8ccfa7b17b9018ca3711cd97b3e18844277`) was generated on the authorized final frozen release (`719bce0`) against `FULL_CODE/data/questions_test.csv` and validated `150/150` (`0` hallucinated prices, `0` invalid citations, `45.35/47.32 ms` mean/P95 latency, `0/0` tokens).

---

## 2. RT-03 Problem Statement

Build an offline-capable conversational shopping assistant for Saffron Retail Group that:

1. Answers natural English and Hinglish shopping questions (including misspelled brand/product-line names and multi-turn follow-ups).
2. Retrieves authoritative products and store policies strictly from the fixed official catalogue (`catalogue.csv` / `catalogue.jsonl`) and policy document (`policy.md`).
3. Chooses only among the three permitted actions: `answer`, `clarify` (when variants disagree or criteria are underspecified), and `refuse` (when out-of-catalogue or unsupported).
4. Never fabricates prices, product IDs, specifications, or policies—every hallucinated price incurs a **−3.0 penalty** under the official evaluator.

---

## 3. Problem Explanation

General-purpose conversational AI models frequently fail strict retail grounding in five concrete ways:

- **Price & attribute hallucinations:** Confusing customer budget numbers (`under ₹2,000`), MRP values, or neighboring SKUs with actual selling prices.
- **Misleading verification or stale UI evidence:** Showing a verified badge or product grid for irrelevant recommendations, social greetings, or asynchronous responses from an earlier turn.
- **Bilingual code-mixing & orthography variance:** Queries like `"blutooth speekers saste wale"`, `"Cash on delivery kitne rupaye tak available hai?"`, or split/joined CamelCase names (`RippleFlex` vs `ripple flex`).
- **Context contamination:** Failing to separate social turns (`"hi"`, `"thanks"`), topic switches, or independent store policy questions (`"Is shipping free for ₹499?"`) from prior product filters.
- **Variant ambiguity:** Answering with one price when multiple matching variants differ on selling price or stock status.

---

## 4. Proposed Solution

RealityCheck eliminates hallucinated retail claims by making **authoritative structured retrieval and deterministic verification**—not open-ended text generation—the core reasoning backbone:

1. **Deterministic Bilingual Query Intelligence:** Normalizes Unicode/CamelCase/units while preserving SKUs, detects social vs shopping/policy intents, enforces multilingual trust-boundary rules, resolves follow-up references, and extracts hard constraints and requested facts.
2. **Constraint-Aware Hybrid Retrieval:** Combines exact SKU lookup, SQLite FTS5 BM25 (`fts5_search.db`), RapidFuzz entity/fuzzy matching, character n-grams, and offline `all-MiniLM-L6-v2` 384-d embeddings searched inside an isolated FAISS subprocess worker (`faiss_worker.py`).
3. **Evidence-Driven Decision Engine:** Analyzes evidence sufficiency, variant agreement across full eligible sets, and policy conditions to select `answer`, `clarify`, or `refuse`.
4. **FactGate 2.0 & PriceGuard:** Independently verifies every product ID, selling price, MRP, attribute, numeric comparison, policy subsection alignment, and relevance constraint against SQLite before releasing any response.

---

## 5. Main Features

- **Same Engine Across UI and Batch Evaluation:** `ShoppingAssistantService` powers both `POST /api/v1/chat` and `FULL_CODE/scripts/generate_predictions.py`.
- **Product Recognition & Catalogue Coverage:** Normalizes `&` categories, covers all `10` official categories and `91` subcategories, resolves all `5,000` SKUs/titles, and grounds unrecognized nouns cleanly via SQLite FTS5 & lexicon checks so absent items (e.g., `keychain`, `umbrella`, `belt`) refuse accurately without unrelated recommendations.
- **Customer Feedback & Missing-Product Requests:** Assistant messages include accessible thumbs-up/thumbs-down controls, a contextual **"Request this product"** flow on absent-product refusals, structured issue categories, optional comments, duplicate protection (`409`), and durable SQLite persistence (`feedback.db`) without ever mutating catalogue prices automatically.
- **Authenticated Admin Portal (`/admin`) & Isolated Sandbox Catalogue:** Salted PBKDF2-HMAC-SHA256 login (`configure_admin.py` / environment variables), live customer feedback analytics (`total`, positive/negative, missing-product demand, incorrect-answer reports, `Pending`/`Under Review`/`Resolved`/`Rejected` workflow with admin notes & audit trail), and optional isolated Sandbox CRUD + inventory management synchronized with FTS5/FAISS while keeping the Official `5,000`-product catalogue immutable.
- **Natural Conversational & Bilingual Handling:** Handles English, Romanized Hindi (Hinglish), Devanagari numerals, greetings, gratitude, mixed greeting+shopping turns, and explicit refusals cleanly without fake citations.
- **Evidence-Synchronized React UI:** Progressive markdown streaming, canonical product cards bound by `(conversationId, messageId, responseId)`, local bespoke SVG category/subcategory illustrations, slide-over Evidence Inspector, Catalogue, Compare, Store Policies, FactGate Lab, EvalLab, System Status, and Admin Portal pages.
- **100% Air-Gapped Offline Execution:** Local SQLite DB, prebuilt FTS5 & FAISS indexes, pre-cached MiniLM weights, and bundled `@fontsource` web fonts produce `0` external network requests.

---

## 6. Architecture Diagram

```text
+-----------------------------------------------------------------------+
|                         Interface Layer                               |
|  React 19 + TypeScript (Strict) UI  <-->  FastAPI REST & SPA Server   |
|  (Progressive Reveal, Evidence Sync)       (CORSMiddleware, Headers,  |
|                                             1 MiB Body Guard, Pydantic|
+-----------------------------------+-----------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|                        Core Business Logic                            |
|  ShoppingAssistantService (transport-independent)                     |
|   ├── ConversationStateManager & TopicSwitchDetector (SQLite Memory)  |
|   ├── QueryPlanner, ConversationalIntent & TrustBoundary              |
|   ├── DecisionEngine, EvidenceSufficiency & VariantFactAgreement      |
|   └── FactGate 2.0 + PriceGuard (Price/Policy/Attribute/Relevance)    |
+-----------------------------------+-----------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|                       Data, Search & AI Layer                         |
|  ProductRepository & PolicyRepository (Read-Only Parameterized SQLite)|
|  LexicalSearch (FTS5) + FuzzySearch (RapidFuzz)                       |
|  SemanticSearch (all-MiniLM-L6-v2 -> Isolated FAISS Worker Subprocess)|
|  Optional Local LLM (Qwen2.5-1.5B-Instruct-GGUF, disabled by default) |
+-----------------------------------------------------------------------+
```

---

## 7. End-to-End Request Lifecycle

1. **Ingress Validation:** FastAPI validates headers (`X-Session-Token`), enforces the `1 MiB` (`MAX_REQUEST_BODY_BYTES`) request body limit, validates Pydantic `ChatTurnRequest` (`extra="forbid"`), and routes to `ShoppingAssistantService.handle_turn()`.
2. **State & Context Resolution:** `ConversationStateManager` loads prior turn history from `conversations.db`, classifies topic transitions (`new_topic`, `refinement`, `policy_branch`, `social`), and resolves clarifying replies or ordinal references.
3. **Query Planning & Trust Boundary:** `QueryNormalizer` preserves SKU tokens (`SKU-...`) while normalizing units (`65W` → `65 W`, CamelCase split). Multilingual prompt-injection / fabrication attempts and unsupported transaction execution requests (checkout, refunds) are flagged deterministically.
4. **Hybrid Retrieval:** `ProductRetrievalEngine` / `PolicyRetrievalEngine` execute exact SQL lookup, FTS5, RapidFuzz, character n-gram, and FAISS cosine channels, fusing rankings with `CategoryGate` and hard attribute/budget/stock filtering (`ConstraintEvaluator`).
5. **Decision & Grounded Composition:** `DecisionEngine` evaluates sufficiency and `VariantFactAgreement` across matching candidates, composing answers directly from authoritative SQLite fields.
6. **FactGate 2.0 Release Gate:** `PriceGuard` masks SKUs, verifies every currency figure and SKU claim, checks policy topic relevance, verifies comparisons/attributes, enforces `MAX_CITED_PRODUCTS = 10`, and returns `VERIFIED`, `REPAIRED`, `NOT_APPLICABLE`, or fail-closed `clarify`/`refuse`.
7. **State Commit & UI Sync:** Verified turn diagnostics and `SubmissionRecord` are committed to SQLite and rendered progressively on the client with synchronized evidence inspection.

---

## 8. Technology Stack & Selection Rationale

| Layer | Technology | Rationale |
|---|---|---|
| **Backend API** | Python `3.13.14`, FastAPI `0.168.0`, Pydantic `2.14.4` | Strict schema validation (`extra="forbid"`), typed contracts, async static SPA serving |
| **Storage & Lexical Index** | SQLite `3` (read-only URI `?mode=ro` + FTS5) | Zero-daemon embedded storage, parameterized SQL safety, BM25 keyword search |
| **Fuzzy & Semantic AI** | RapidFuzz `3.14.7`, `all-MiniLM-L6-v2` (`90.9 MB`), `faiss-cpu` `1.16.1` | Fast CPU typo tolerance + dense semantic recall isolated in a dedicated single-thread subprocess worker |
| **Frontend UI** | React `19.3.1`, TypeScript `7.0.2` (`strict`), Vite `8.4.2`, Tailwind CSS `4.3.5`, TanStack Query `5`, Zustand `5`, Recharts `3` | High-contrast editorial Material-Minimalist UX, local fonts via `@fontsource/*`, offline bundle (`0` CDNs) |
| **Testing** | Pytest `9.2.0`, Vitest `5.1.2`, Playwright `1.66.0` | Automated unit/integration coverage plus real Chromium offline verification |

---

## 9. Repository Structure

```text
.
├── README.md
├── FINAL_VALIDATION_REPORT.md        # Consolidated audit, security, cleanup & compliance report
├── RELEASE_MANIFEST.json             # Machine-readable release metadata & checksums
├── .gitignore
├── submission/
│   └── R3_predictions.jsonl          # Final validated 150-question predictions (from frozen 719bce0)
└── FULL_CODE/
    ├── .env.example
    ├── requirements.txt
    ├── evaluate.py                   # Official unchanged competition evaluator
    ├── download_models.py            # Official model downloader
    ├── sample_submission.jsonl       # Official format reference
    ├── baseline/baseline.py          # Official competition baseline
    ├── data/                         # Official immutable CSV/JSONL/MD datasets
    ├── models/                       # Pre-cached MiniLM & optional Qwen GGUF
    ├── storage/                      # Generated local SQLite DBs & FAISS/FTS5 indexes
    ├── evaluation/
    │   ├── factual_oracle.py         # Independent SQLite/policy fact oracle
    │   └── reports/                  # Stored JSON/JSONL evaluation artifacts (EvalLab)
    ├── docs/
    │   ├── PACK_README.md            # Official competition problem pack README (unchanged)
    │   └── MODELS.md                 # Official model recommendations & licences (unchanged)
    ├── scripts/                      # Data prep, indexing, prediction CLI, readiness & startup
    ├── backend/
    │   ├── app/
    │   │   ├── main.py               # FastAPI routes, middleware, SPA serving
    │   │   ├── core/                 # Settings & domain exceptions
    │   │   ├── database/             # Context-managed SQLite schema & connections
    │   │   ├── repositories/         # Product, Policy & Metadata SQLite repositories
    │   │   ├── retrieval/            # Normalizer, Lexicon, FTS5, RapidFuzz, FAISS worker
    │   │   ├── intelligence/         # Bilingual NLU, Intent, Constraints, Planner
    │   │   ├── conversation/         # Persistent SQLite dialogue memory & topic switch
    │   │   ├── decision/             # Evidence sufficiency & variant agreement engine
    │   │   ├── response/             # Grounded response & citation builders
    │   │   ├── verification/         # FactGate 2.0, PriceGuard, Policy/Comparison verifiers
    │   │   ├── llm/                  # Optional local GGUF interface (disabled by default)
    │   │   ├── schemas/              # Pydantic API & submission models
    │   │   └── services/             # ShoppingAssistantService & dataset loaders
    │   └── tests/                    # 27 Pytest test suites (209 tests)
    └── frontend/
        ├── index.html
        ├── public/                   # favicon.svg & site.webmanifest
        ├── src/                      # React pages, components, API client, store, Vitest tests
        └── e2e_realitycheck_2_3.mjs  # Offline Playwright browser & responsive test suite
```

---

## 10. Installation Instructions

**Tested Environment:** macOS `27.0` (`arm64`), Python `3.13.14`, Node.js `v24.20.0`, npm `11.19.0`.

```bash
# 1. Create Python virtual environment and install pinned backend dependencies
python3 -m venv FULL_CODE/.venv
FULL_CODE/.venv/bin/pip install --upgrade pip
FULL_CODE/.venv/bin/pip install -r FULL_CODE/requirements.txt

# 2. Install frontend dependencies from committed package-lock.json and build static bundle
cd FULL_CODE/frontend
npm ci
npm run build
cd ../..
```

---

## 11. Environment Variable Documentation

See [FULL_CODE/.env.example](FULL_CODE/.env.example). No external API keys or credentials are required.

| Variable | Default | Purpose |
|---|---|---|
| `REALITYCHECK_APP_NAME` | `"RealityCheck"` | Service display title |
| `REALITYCHECK_TEAM_NAME` | `"Team Infinity Matrix"` | Team identifier in health/docs |
| `REALITYCHECK_ENV` | `"production"` | Runtime mode identifier |
| `REALITYCHECK_DATA_DIR` | `"data"` | Path (relative to `FULL_CODE/`) holding competition files |
| `REALITYCHECK_DB_PATH` | `"storage/realitycheck.db"` | Generated SQLite catalogue & policy database |
| `REALITYCHECK_CONVERSATIONS_DB_PATH` | `"storage/conversations.db"` | Persistent conversation memory SQLite store |
| `REALITYCHECK_FEEDBACK_DB_PATH` | `"storage/feedback.db"` | Persistent SQLite customer feedback & review audit store |
| `REALITYCHECK_PERSISTENT_DIR` | `None` *(set `/app/FULL_CODE/persistent` on Railway)* | Auto-routes `conversations.db`, `feedback.db`, and `sandbox/` onto mounted volume |
| `REALITYCHECK_INDEXES_DIR` | `"storage/indexes"` | FTS5 & FAISS index directory |
| `REALITYCHECK_MODELS_DIR` | `"models"` | Pre-cached local Hugging Face / GGUF models |
| `REALITYCHECK_REPORTS_DIR` | `"evaluation/reports"` | Stored EvalLab report directory |
| `REALITYCHECK_ADMIN_USERNAME` | `"admin"` | Administrator login username (configurable) |
| `REALITYCHECK_ADMIN_PASSWORD_HASH` | `None` *(env or `configure_admin.py`)* | Salted `pbkdf2_sha256` hash (zero hardcoded credentials) |
| `REALITYCHECK_API_PREFIX` | `"/api/v1"` | FastAPI versioned API prefix |
| `REALITYCHECK_ENABLE_OPTIONAL_LLM` | `false` | Enables optional local GGUF wording layer when `true` |
| `REALITYCHECK_CORS_ALLOWED_ORIGINS` | Local localhost/127.0.0.1 UI origins | Strict `CORSMiddleware` allowlist (`allow_credentials=True` for admin cookie/Bearer auth) |
| `HF_HUB_OFFLINE` / `TRANSFORMERS_OFFLINE` | `1` (recommended at runtime) | Guarantees zero outbound Hugging Face hub network calls |

---

## 12. Dataset Location & Initialization

Official synthetic competition files reside in `FULL_CODE/data/` (root `/data/` is git-ignored; `FULL_CODE/data/` is tracked for standalone GitHub/Railway Docker builds) and are preserved byte-for-byte (`12/12` SHA-256 verified):

```bash
# 1. Validate official CSV/JSONL/MD files and build SQLite database (storage/realitycheck.db)
FULL_CODE/.venv/bin/python FULL_CODE/scripts/prepare_data.py

# 2. Build offline FTS5 & FAISS vector indexes with SHA-256 manifest fingerprints
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 FULL_CODE/.venv/bin/python FULL_CODE/scripts/build_search_indexes.py

# 3. Validate index consistency & manifests
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 FULL_CODE/.venv/bin/python FULL_CODE/scripts/validate_search_indexes.py
```

---

## 13. Model Setup & Offline Execution

```bash
# Download official offline models once while connected (places weights under FULL_CODE/models/)
(cd FULL_CODE && ../.venv/bin/python download_models.py 2>/dev/null || .venv/bin/python download_models.py)
```

During offline execution/judging, enforce offline environment flags:

```bash
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
```

---

## 14. Application Startup & Railway Docker Deployment

### Local Production Run

```bash
# 1. Pre-start readiness & 12-file competition checksum gate
FULL_CODE/.venv/bin/python FULL_CODE/scripts/check_readiness.py --prestart

# 2. Configure PBKDF2 admin password locally (gitignored) or export REALITYCHECK_ADMIN_PASSWORD_HASH
FULL_CODE/.venv/bin/python FULL_CODE/scripts/configure_admin.py --username admin

# 3. Start same-origin offline production server (FastAPI + React dist on http://127.0.0.1:8000)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ./FULL_CODE/scripts/start_production.sh
```

- **Web Application:** `http://127.0.0.1:8000/`
- **Interactive OpenAPI Docs:** `http://127.0.0.1:8000/docs`

### Single-Service Docker & Railway Deployment

The repository ships a multi-stage [Dockerfile](Dockerfile), [.dockerignore](.dockerignore), [railway.toml](railway.toml), and [docker_entrypoint.sh](FULL_CODE/scripts/docker_entrypoint.sh) that build the React UI, cache pinned `all-MiniLM-L6-v2` weights (keeping optional Qwen disabled and omitted), pre-build the immutable Official `realitycheck.db` + FTS5/FAISS indexes, bind `0.0.0.0:${PORT:-8000}`, and expose `/api/v1/health`.

1. **Local Docker verification:**
   ```bash
   docker build -t realitycheck:prod .
   docker volume create rc_persistent
   docker run -d --name realitycheck -p 8000:8000 \
     -e PORT=8000 \
     -e REALITYCHECK_PERSISTENT_DIR=/app/FULL_CODE/persistent \
     -e REALITYCHECK_ADMIN_USERNAME=admin \
     -e REALITYCHECK_ADMIN_PASSWORD_HASH='<pbkdf2_sha256_hash>' \
     -e REALITYCHECK_ADMIN_SESSION_SECRET='<random_hex_secret>' \
     -v rc_persistent:/app/FULL_CODE/persistent \
     realitycheck:prod
   ```
2. **Railway setup:**
   - Connect Railway to `https://github.com/rm934022-bit/RealityCheck.git` (uses `railway.toml` -> `Dockerfile`, healthcheck `/api/v1/health`).
   - Attach a **Railway Persistent Volume** mounted at **`/app/FULL_CODE/persistent`** so customer feedback (`feedback.db`), conversations (`conversations.db`), admin sessions, and sandbox catalogue state persist across restarts without shadowing baked Official catalogue assets in `/app/FULL_CODE/storage/`.
   - Set environment variables: `REALITYCHECK_PERSISTENT_DIR=/app/FULL_CODE/persistent`, `REALITYCHECK_ADMIN_USERNAME=admin`, `REALITYCHECK_ADMIN_PASSWORD_HASH` (generated via `configure_admin.py --print-env-only`), `REALITYCHECK_ADMIN_SESSION_SECRET`, `REALITYCHECK_ENABLE_OPTIONAL_LLM=false`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`.
   - `RAILWAY_PUBLIC_DOMAIN` is automatically added to CORS allowed origins and HTTPS admin cookies are enabled behind Railway's TLS proxy.

---

## 15. API Overview

| Method & Endpoint | Purpose |
|---|---|
| `GET /api/v1/health` · `GET /api/v1/ready` | Service health & verified SQLite dataset readiness |
| `GET /api/v1/products` · `GET /api/v1/products/{product_id}` | Paginated filtered/sorted product catalogue & authoritative SKU records |
| `GET /api/v1/categories` | Category & subcategory counts from SQLite |
| `GET /api/v1/policies` · `GET /api/v1/policies/{section_id}` | Store policy sections & exact subsection passages |
| `POST /api/v1/retrieval/products` · `POST /api/v1/retrieval/policies` | Direct hybrid retrieval diagnostics |
| `POST /api/v1/intelligence/parse` · `POST /api/v1/intelligence/analyze` | QueryPlan & entity/constraint inspection |
| `POST /api/v1/chat` · `/api/v1/conversations/*` | Token-scoped (`X-Session-Token`) multi-turn chat & isolated session persistence |
| `POST /api/v1/feedback` · `GET /api/v1/feedback/session` | Persistent SQLite customer feedback & missing-product requests with duplicate protection |
| `POST /api/v1/admin/auth/*` · `/api/v1/admin/feedback*` | Authenticated admin feedback metrics, search/filter, status triage & review audit trail |
| `GET/POST/PUT/PATCH/DELETE /api/v1/admin/products*` | Authenticated isolated Sandbox catalogue/inventory CRUD synchronized with FTS5 & FAISS |
| `POST /api/v1/verification/verify` · `GET /api/v1/verification/status` | Standalone FactGate 2.0 & PriceGuard diagnostic verifier |
| `GET /api/v1/evaluation/summary` · `/runs` · `/comparison` · `/failures` | Stored EvalLab benchmark reader |

---

## 16. Testing Instructions

```bash
# Backend automated unit, integration, NLU, FactGate & security tests (25 suites)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 FULL_CODE/.venv/bin/pytest FULL_CODE/backend/tests -q

# Frontend TypeScript strict check, Vitest unit suite, and production build
cd FULL_CODE/frontend && npx tsc -b && npm test -- --run && npm run build && cd ../..

# Offline headless Chromium E2E test (against live production server on port 8000)
RC_URL=http://127.0.0.1:8000 node FULL_CODE/frontend/e2e_realitycheck_2_3.mjs

# Official blind evaluation runner for independently authored unseen prompts
FULL_CODE/.venv/bin/python FULL_CODE/scripts/run_blind_eval.py --input /path/to/unseen.jsonl --output /path/to/out.jsonl
```

---

## 17. Official Evaluation Methodology

Scored strictly by unchanged [FULL_CODE/evaluate.py](FULL_CODE/evaluate.py):

$$\text{question\_score} = \text{action\_correct} \times (0.4 + 0.3 \times \text{grounded} + 0.3 \times \text{helpful}) - 3 \times \text{hallucinated\_prices}$$

- Maximum primary score is `1.0000`.
- Permitted actions: `answer`, `clarify`, `refuse`.
- Citing more than `10` products eliminates product, fact, and clarification credit.

```bash
# Evaluate against official development set (do NOT tune on questions_test.csv)
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 FULL_CODE/.venv/bin/python FULL_CODE/scripts/generate_predictions.py \
  --questions FULL_CODE/data/questions_dev.csv \
  --out /tmp/dev_preds.jsonl
FULL_CODE/.venv/bin/python FULL_CODE/evaluate.py \
  --submission /tmp/dev_preds.jsonl \
  --truth FULL_CODE/data/questions_dev_truth.jsonl \
  --data-dir FULL_CODE/data
```

---

## 18. Actual Evaluation Results

- **Official Baseline (`baseline/baseline.py` on `questions_dev.csv`, stored baseline report):** `0.7315` primary score (`82.50%` action accuracy, `0` hallucinated prices).
- **RealityCheck Current Production Engine (`questions_dev.csv`, `n=40`, measured after audit fixes via unchanged `evaluate.py`):**
  - **Primary Score:** `1.0000`
  - **Action Accuracy / Refusal F1 / Clarify F1:** `1.000` / `1.000` / `1.000`
  - **Groundedness / Helpfulness (when action right):** `1.000` / `1.000`
  - **Hallucinated Prices:** `0`
  - **Tokens In / Out:** `0.0` / `0.0`
- **Backend Automated Tests (`FULL_CODE/backend/tests/`):** `209 passed` (`27` suites, including official coverage for `10/10` categories, `91/91` subcategories, `5,000/5,000` SKUs/titles, `100+` out-of-catalogue queries, feedback workflows, duplicate protection, admin auth, and sandbox isolation).
- **Frontend Unit & Build (`FULL_CODE/frontend/`):** `tsc -b` (`0` errors), Vitest (`16/16 passed`), Vite production bundle.
- **Offline Browser E2E:** Verified full jury workflow offline (`keychain` absent refusal -> submit product request -> admin overview & feedback triage -> `Resolved` persistence across server restart -> `0 px` mobile overflow at `375px` -> `0` console/page errors).
- **Important Disclosure:** Development and internal regression suites (`questions_dev.csv`, `frozen_heldout_cases_2_1.jsonl`, `open_world_300_cases.jsonl`, `audit_50_unseen.jsonl`) are regression benchmarks—not guarantees of `100%` accuracy on unseen real-world queries. Full breakdown resides in `FULL_CODE/evaluation/reports/`.

---

## 19. Security & Factual Verification Mechanisms

- **FactGate 2.0 & PriceGuard:** Validates every cited SKU, policy subsection, numeric price, discount, attribute, comparison direction, and query-to-answer relevance before output release; masks SKU strings containing currency substrings (`SKU-4CTINR8P`, `SKU-RS6WOT7G`) prior to free-text amount parsing.
- **Multilingual Trust Boundary:** Rejects adversarial prompt-injection requests attempting to override prices, invent fake SKUs, redefine attributes, or trigger unsupported checkout/refund execution.
- **SQL & Request Hardening:** `100%` parameterized SQLite queries (`?mode=ro` on catalogue access), Pydantic `extra="forbid"`, `1 MiB` (`1,048,576` bytes) request size guard (`413`), strict `CORSMiddleware` allowlist, security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`), per-conversation `X-Session-Token` ownership hashing, and sanitized `503`/`500` error responses with zero stack-trace or filesystem-path leakage.

---

## 20. AI Usage Declaration

- **Planning, Architecture & Documentation Assistance:** ChatGPT was used for architectural brainstorming, test-scenario ideation, and documentation drafting assistance.
- **AI-Assisted Software Engineering & Verification:** Google Antigravity was used for code implementation, refactoring, automated test writing, browser verification, and repository auditing under developer review.
- **Runtime Embedding AI Model:** `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0, `90.9 MB`) runs locally for 384-d semantic retrieval inside an isolated FAISS worker process.
- **Optional Local LLM:** `Qwen/Qwen2.5-1.5B-Instruct-GGUF` (Apache-2.0) is cached locally via `download_models.py`, verified for offline loading, and **disabled by default** (`enable_optional_llm=False`).

---

## 21. Third-Party Libraries & Licences

| Component / Package | Role | Licence |
|---|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` | Offline semantic embeddings | Apache-2.0 |
| `Qwen/Qwen2.5-1.5B-Instruct-GGUF` (optional, disabled) | Offline local instruction LLM | Apache-2.0 |
| FastAPI, Pydantic, Pydantic-Settings, Pytest, Tailwind CSS, Vitest, Zustand, Recharts, TanStack Query, Lucide React | Backend API, schemas, frontend & tests | MIT |
| Pandas, NumPy, SciPy, Scikit-learn, Uvicorn, HTTPX, Motion | Data processing, serving & UI animation | BSD-3-Clause / BSD |
| RapidFuzz | Fuzzy entity matching | MIT |
| FAISS (`faiss-cpu`) | Dense vector similarity search | MIT |
| PyTorch (`torch`) | MiniLM inference runtime | BSD-3-Clause |
| Hugging Face `transformers`, `huggingface_hub`, `safetensors`, Playwright | Model loading & browser E2E testing | Apache-2.0 |
| Inter, Plus Jakarta Sans, JetBrains Mono (`@fontsource/*`) | Locally bundled typography | SIL OFL-1.1 |

---

## 22. Starter Code & Template Declarations

The 12 official ZENITH’26 RT-03 files (`PACK_README.md`, `MODELS.md`, `evaluate.py`, `download_models.py`, `sample_submission.jsonl`, `baseline.py`, `catalogue.csv`, `catalogue.jsonl`, `policy.md`, `questions_dev.csv`, `questions_dev_truth.jsonl`, `questions_test.csv`) originate from the official competition starter pack and remain **100% unmodified byte-for-byte** (verified via SHA-256 checksums in [check_readiness.py](FULL_CODE/scripts/check_readiness.py)). All application architecture, NLU, retrieval, verification, and React frontend modules were written for RealityCheck on top of those official contracts.

---

## 23. Known Limitations

- **Open-World Category Ambiguity (`OW-162`):** Query `"need bags for 15 inch laptop"` matches both `Laptop Sleeves` and `Backpacks` carrying `fits_laptop_upto_in >= 15` (`1` remaining mismatch across `350` adjudicated open-world turns).
- **Deterministic Grammar Envelope:** Unseen regional slang or implicit pragmatics outside normalization/RapidFuzz bounds conservatively trigger `clarify` rather than risking hallucinated claims.
- **Uninstalled External Static Linters in Offline Venv:** `ruff`, `mypy`, `eslint`, and `prettier` are not installed in the current offline virtual environment/node packages; static checks were performed with TypeScript (`tsc -b`), custom Python AST checks, and automated suites.
- **Narrow-Viewport (`375px`) SHA-256 Display:** Diagnostic `/system` overflows horizontally (`540px > 375px`) when showing unbroken 64-character SHA-256 hashes; all shopping routes fit `320px–1920px` at `0px` overflow.

---

## 24. Team Contributions & Eligibility Statement

Developed by **Team Infinity Matrix** for **ZENITH’26 (Problem Statement RT-03 / R3)** prior to the on-site round, using the official competition datasets, starter evaluator, open-licence models/libraries declared above, and transparent AI coding/planning assistance (ChatGPT and Antigravity). Team Infinity Matrix will confirm pre-event preparation compliance under ZENITH’26 competition rules with the event organizers.
