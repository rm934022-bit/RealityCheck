# AI Assistance Disclosure (`AI_USAGE.md`)

This document records the exact role of AI tools in building and operating **RealityCheck** (ZENITH'26 · Track: Retail · Problem ID: RT-03) in accordance with competition transparency rules.

## 1. AI Assistance Used During Development
- **Engineering & UI Scaffolding:** AI coding assistance was used to design and implement the modular FastAPI backend, SQLite/FAISS retrieval pipeline, React/TypeScript storefront, Pytest suites, and technical documentation, with all generated code verified against live tests and production builds.
- **Studio Product Visuals (`frontend/public/products/`):** Six matching studio product images (`rc-app-101.jpg`, `rc-ftw-201.jpg`, `rc-elc-301.jpg`, `rc-hom-401.jpg`, `rc-hom-403.jpg`, `rc-bag-501.jpg`) were generated specifically to match those exact 6 synthetic development catalogue items so no misleading stock photos are used. Remaining SKUs use deterministic colour/material spec tiles.

## 2. Runtime Models in the Application
- **Dense Retrieval Embeddings:** Configured for `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions) or any organiser-supplied Sentence Transformer model via `EMBEDDING_MODEL_PATH` / `EMBEDDING_MODEL_NAME`.
- **Conversational Grounded Generation (`ModelAdapter`):**
  - `deterministic`: Zero-hallucination offline synthesizer (`DeterministicGroundedAdapter`) used by default on CPU when no external instruct model weights are configured.
  - `transformers`: Local HuggingFace `AutoModelForCausalLM` adapter for organiser-supplied small instruct models.
  - `openai_compatible`: HTTP client for local `Ollama` / `llama.cpp` / `vLLM` endpoints.
- **Deterministic Fact Verification:** All prices, stock counts, SKU IDs, attributes, ratings, and policy section references are enforced deterministically by `RealityCheckVerifier` (`backend/app/verification/verifier.py`) rather than trusting LLM prose.

## 3. Data & Evaluation Integrity
- No official 5,000-product catalogue, official policy documents, 150 official questions, or `evaluate.py` were present in the workspace during build.
- All included development products (`data/dev/products.json`), demonstration policies (`data/dev/policies.json`), and test cases (`evaluation/dev_test_cases.json`) are explicitly labelled as synthetic development fixtures.
- Unmeasured metrics (such as `answer_helpfulness` without a judge rubric) are displayed as `Not evaluated`.
