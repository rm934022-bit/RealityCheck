# System Architecture — RealityCheck 2.2

**Team:** Infinity Matrix · **Release:** `2.2.0` (Frozen app checkpoint `c5fcaed` / tag `v2.2.0-app-freeze`)  
**Runtime Stack:** Python `3.13.14` (macOS ARM64), FastAPI `0.168.0`, Pydantic `2.14.4`, SQLite `3.50.4` (FTS5), PyTorch `2.15.0`, `sentence-transformers 6.3.0`, `faiss-cpu 1.16.1`, `rapidfuzz 3.14.7`, React 19 + TypeScript + Vite 6 + Tailwind CSS + Motion + Recharts.

---

## 1. End-to-End Architecture

```text
React Frontend (FULL_CODE/frontend/dist/ served same-origin by FastAPI)
  ├── AssistantPage (ProgressiveMarkdown, CitationPopover, ChatRecommendationStrip, EvidenceInspector)
  ├── CataloguePage, ProductDetailPage, ComparePage, PoliciesPage
  └── EvaluationPage (EvalLab), VerificationLabPage (FactGate Lab), SystemStatusPage
         │  HTTPS / HTTP JSON (/api/v1/*)
         ▼
FastAPI Application (FULL_CODE/backend/app/main.py)
  └── Shared ShoppingAssistantService (powers UI chat AND batch scripts/generate_predictions.py)
         ├── 1. ConversationStateManager (FULL_CODE/storage/conversations.db, isolated sessions + topic reset)
         ├── 2. TrustBoundary (bilingual prompt injection, rule-override, attribute-coercion & hypothetical guards)
         ├── 3. Intelligence Pipeline (QueryNormalizer, ExpressionLexicon, IntentClassifier, NumericParser, AttributeMapper, PolicyTopicRegistry, ContextReferenceParser, ComparisonParser, SuperlativeParser)
         ├── 4. Hybrid Retrieval Engine (Exact SKU + FTS5 + RapidFuzz + CategoryGate + FAISS/MiniLM Subprocess Worker)
         ├── 5. Deterministic Decision Engine (evidence sufficiency, variant-agreement check, answer / clarify / refuse)
         └── 6. FactGate 2.0 (PriceGuard w/ SKU masking, Attribute & Policy Verification, Relevance & Completeness Scoping)
```

---

## 2. Core Engineering Decisions

1. **Same Engine for Live Chat, Batch Submission & Verification Lab:**
   Both interactive `/api/v1/chat` and CLI `generate_predictions.py` execute `ShoppingAssistantService.handle_turn(...)`. `VerificationLabPage` (`/verification`) runs real FactGate validation using the production query planner rather than bypassed mocks.
2. **Subprocess FAISS Worker (`semantic_worker.py`):**
   OpenMP conflicts on macOS ARM64 (`torch` + `faiss-cpu` + `uvicorn`) are eliminated by running `all-MiniLM-L6-v2` embeddings and FAISS cosine search inside an isolated persistent subprocess communicating over JSON stdin/stdout.
3. **Content-Hash Stale Index Detection:**
   Index integrity validates deterministic SQLite & corpus SHA-256 fingerprints (`corpus_content_sha256` and `sqlite_content_sha256` inside `products_manifest.json`) rather than row count alone, detecting edited prices, stock statuses, or attribute changes even when product count remains `5,000`.
4. **SKU-Token Isolation in `PriceGuard` (`price_validator.py`):**
   Product identifiers (`SKU-*`) are masked into digit-free alphabetic placeholders before rupee/number scanning and restored afterwards, preventing currency regexes from altering substrings like `SKU-20RS7G87` or `SKU-4CTINR8P`, and post-render verification ensures rendered SKUs match `cited_product_ids`.
5. **Scoped Verification Honesty in FactGate 2.0 (`fact_gate.py`):**
   FactGate evaluates factual grounding **and** query-intent relevance/completeness separately (`verification_scope`, `facts_verified`, `relevance_verified`). Zero-evidence `clarify` turns emit `verification_scope="insufficient_evidence"` (`UNSUPPORTED`) instead of misleadingly receiving green `VERIFIED` badges.
6. **Progressive Revealed Verified Text (Frontend 2.2):**
   The backend completes full FactGate verification before sending JSON; `ProgressiveMarkdown.tsx` reveals verified prose progressively (`Normal`, `Fast`, `Instant`, with stop/skip/copy/retry controls and cursor suppression on historical reload) without ever altering authoritative SKU strings or prices.
7. **Zero-LLM Default (`use_optional_llm=False`):**
   Local `all-MiniLM-L6-v2` (`90.9 MB`, Apache-2.0) supplies offline semantic retrieval; optional `Qwen2.5-1.5B-Instruct-GGUF` exists locally on disk (`1.0 GB`) but remains disabled by default (`0` instruction tokens).
