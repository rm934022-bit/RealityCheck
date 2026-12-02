# RealityCheck — Evidence-Grounded AI Shopping Assistant

**Competition:** ZENITH'26 – The AI Voyage  
**Track:** Retail · **Problem ID:** RT-03 (*The Conversational Shopping Assistant That Doesn't Lie*)  
**Team:** Infinity Matrix · Bannari Amman Institute of Technology  

RealityCheck is an evidence-grounded retail shopping assistant and storefront built on SQLite, FAISS, Sentence Transformers, FastAPI, and React. Unlike unconstrained generative chatbots, RealityCheck executes structured SQLite filtering + dense semantic retrieval and validates every SKU ID, price, stock status, specification, rating, and policy reference through a deterministic verification layer before anything reaches the user.

---

## Key Capabilities

1. **Three-Path Honest Reasoning**
   - **Verified Answer:** Sufficient evidence exists; prices and stock render directly from SQLite records.
   - **Clarification:** Singular queries matching multiple catalogue items (e.g., *"What's the price of the blue running shoe?"*) ask the shopper to select the intended SKU instead of guessing a price.
   - **Refusal:** Out-of-catalogue products (*"Do you sell iPhones?"*), unsupported attributes, empty filter intersections, and prompt-injection override attempts trigger transparent evidence-backed refusals.
2. **Multi-Turn Constraint Retention:** Accumulates category, budget (`under ₹2,000`), colour, material, brand, size, and minimum rating across turns, supporting short, misspelled, and code-mixed queries (`"blck cottn shrt 2000 ke andar"`).
3. **Configurable Official Data Ingestion:** Currently includes a clearly labelled **synthetic development catalogue** (`data/dev/products.json`, 64 SKUs) and **demonstration policies** (`data/dev/policies.json`, 8 sections). Official 5,000-product CSV/JSON datasets and policies drop into `data/official/` without modifying application logic.
4. **Judge Evaluation Workspace:** Measures groundedness, refusal accuracy, clarification accuracy, price verification, citation coverage, response latency, and token usage—never fabricating unmeasured scores (unrun or rubric-dependent metrics display `Not evaluated`).

---

## Project Layout

```text
zenith/
├── backend/          # FastAPI API, NLU parser, SQLite store, hybrid FAISS retriever, verification engine
├── frontend/         # React + TypeScript + Vite + Tailwind CSS + Lucide icons
├── data/
│   ├── dev/          # Clearly labelled synthetic dev catalogue & demonstration policies
│   ├── official/     # Drop-in directory for official RT-03 dataset & policy documents
│   └── schema_mapping.json
├── models/           # Local embedding/instruct model weight instructions
├── evaluation/       # Dev test cases (evaluation/dev_test_cases.json) & CLI runner
├── tests/            # Pytest suite (ingestion, retrieval, verification, hallucination blocking, API)
└── documentation/    # ARCHITECTURE.md and API.md
```

---

## Local Setup Instructions

### 1. Backend Setup (Python 3.13+)

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Or invoke directly via .\.venv\Scripts\python.exe

pip install -r requirements-local.txt   # Full local stack (FAISS, Sentence Transformers, PyTorch, Pytest)
# Or for lightweight serverless / NumPy-only runtime: pip install -r requirements.txt
Copy-Item .env.example .env           # Optional; defaults work out of the box
```

Ingest the development dataset and build the FAISS indexes:

```bash
python -m backend.app.ingestion.ingest --source data/dev
python -m backend.app.retrieval.build_index
```

Start the FastAPI backend server:

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend Setup (Node.js 20+ / 24+)

```bash
cd frontend
npm.cmd install     # Use npm.cmd on Windows if PowerShell blocks npm.ps1
npm.cmd run dev
```

Open `http://localhost:5173` in your browser. Vite automatically proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## Swapping in Official RT-03 Dataset & Models

1. Copy the official 5,000-product CSV/JSON catalogue and official retail policy documents into `data/official/`.
2. Update `data/schema_mapping.json` only if column headers differ from configured aliases.
3. Run:
   ```bash
   python -m backend.app.ingestion.ingest --source data/official
   python -m backend.app.retrieval.build_index
   ```
4. Set `EMBEDDING_MODEL_PATH`, `LLM_ADAPTER`, and `LLM_MODEL_PATH` (or `LLM_API_BASE_URL`) in `.env`.
5. If provided, place `evaluate.py` in `evaluation/` and run `python -m evaluation.evaluate_adapter`.

---

## Running Tests & Evaluation

```bash
# Run full automated Pytest suite
python -m pytest -v

# Run evaluation suite CLI
python -m evaluation.evaluate_adapter
```
