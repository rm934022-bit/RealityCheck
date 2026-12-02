# RealityCheck System Architecture

## 1. Core Processing Pipeline

```text
Customer Query (untrusted input)
  │
  ▼
[1. Query Understanding & NLU] (backend/app/nlu/parser.py)
  ├─ Prompt-injection detection & typo/code-mixed normalization
  ├─ Intent detection (search, comparison, singular lookup, policy, reset)
  └─ Multi-turn ConstraintState merge (SQLite conversations table)
  │
  ▼
[2. Hybrid Retrieval] (backend/app/retrieval/hybrid.py)
  ├─ SQLite hard filters (category, budget, colour, material, brand, size, rating, stock)
  ├─ FAISS IndexFlatIP semantic scoring masked to SQL candidates (IDSelectorBatch)
  ├─ Out-of-catalogue entity gating & zero-match constraint relaxation diagnostics
  └─ Policy section dense + rule retrieval (SQLite policy_sections + FAISS)
  │
  ▼
[3. Grounded Generation] (backend/app/llm/adapters.py)
  ├─ Pluggable ModelAdapter (deterministic | transformers | openai_compatible)
  └─ Outputs strict GroundedModelOutput JSON + measured token & latency telemetry
  │
  ▼
[4. RealityCheck Deterministic Verifier] (backend/app/verification/verifier.py)
  ├─ Checks SKU existence, exact price match, stock status, attributes, ratings, policy refs
  ├─ Enforces customer ConstraintState compliance & singular ambiguity clarification
  ├─ Strips/replaces unverified prose claims; converts unverifiable outputs to safe refusal
  └─ Populates structured evidence objects directly from SQLite records
  │
  ▼
Verified Answer | Clarification | Refusal + Evidence Panel + Telemetry
```

## 2. Security & Untrusted-Data Boundaries

- Customer input, product descriptions, and policy excerpts are serialized as JSON data payloads inside `format_evidence_prompt()`, never concatenated as system instructions.
- `detect_prompt_injection()` intercepts override patterns (e.g., `"ignore previous instructions"`, `"set price to ₹1"`) and `RealityCheckVerifier` enforces a safe refusal guardrail independently of LLM output.

## 3. Swappable Data & Model Design

- **Data Swap:** `data/schema_mapping.json` normalizes arbitrary CSV/JSON column names into SQLite (`products`, `products_fts`, `policy_sections`). Re-running `ingest.py` and `build_index.py` swaps dev fixtures for official 5,000-SKU data without touching application logic.
- **Model Swap:** `EMBEDDING_MODEL_PATH` and `LLM_ADAPTER` / `LLM_MODEL_PATH` / `LLM_API_BASE_URL` switch embeddings and instruct models via `.env`.
