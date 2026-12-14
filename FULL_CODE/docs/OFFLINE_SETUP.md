# Offline Setup & Model Licences — RealityCheck 2.0

## Initial One-Time Online Setup
1. Install Python packages (`FULL_CODE/requirements.txt`) and Node packages (`FULL_CODE/frontend/package.json` via `npm ci`), then run `npm run build`.
2. Download pinned embedding model once while online: `cd FULL_CODE && python download_models.py --set small` (caches `sentence-transformers/all-MiniLM-L6-v2` into `models/all-MiniLM-L6-v2/`).

## Runtime Offline Execution (Zero Network Required)
- Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
- All frontend assets (`Plus Jakarta Sans`, `Inter`, `JetBrains Mono` via Fontsource, Lucide SVG icons, custom SVG illustrations, Tailwind CSS, Recharts bundle) are compiled into `FULL_CODE/frontend/dist/`. Zero remote CDN requests are made.
- Verified with Playwright network interception aborting all non-localhost requests (`0` external requests).

## Model & Licence Inventory
| Component | Identifier / Revision | Licence | Local Path & Size | Status & Role |
|---|---|---|---|---|
| **Embedding Model (Active)** | `sentence-transformers/all-MiniLM-L6-v2` @ `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | **Apache-2.0** | `models/all-MiniLM-L6-v2` (~87 MB total; weights 90.9 MB) | Active on CPU (`384`-d) for FAISS hybrid semantic retrieval |
| **Instruction LLM (Optional)** | `Qwen/Qwen2.5-1.5B-Instruct-GGUF` @ `91cad51170dc346986eccefdc2dd33a9da36ead9` | **Apache-2.0** | Not cached (`models/` excludes GGUF) | **Disabled by default (`available=False`)**; production uses 0-token deterministic reasoning + FactGate |

Notice: Fact-finding, filtering, superlatives, decisions, and FactGate verification are deterministic (`tokens_in=0`, `tokens_out=0`).
