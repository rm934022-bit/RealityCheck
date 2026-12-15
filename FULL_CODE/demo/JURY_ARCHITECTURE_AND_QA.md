# RealityCheck 2.2 — Technical Architecture & Expected Jury Q&A

**Team:** Infinity Matrix · **Frozen Checkpoint:** `c5fcaed` (tag `v2.2.0-app-freeze`)

---

## 1. Concise Architecture Pitch (60-Second Technical Summary)

RealityCheck 2.2 separates **semantic/lexical retrieval** from **deterministic factual verification** so the assistant never invents prices, SKUs, or unsupported claims:

1. **Understand:** A bilingual English + Hinglish NLU pipeline (`QueryNormalizer`, `ExpressionLexicon`, `IntentClassifier`, `NumericParser`, `AttributeMapper`, `PolicyTopicRegistry`, `TrustBoundary`) turns natural queries and follow-ups into typed structured plans while preserving active SQLite conversation context.
2. **Retrieve:** Hybrid search combines exact SKU/brand matching, SQLite FTS5 lexical ranking, RapidFuzz typo tolerance, `CategoryGate`, and semantic cosine search (`all-MiniLM-L6-v2` + FAISS running inside an isolated subprocess worker to guarantee macOS OpenMP stability). Content-hash index validation detects any SQLite catalogue mutation even when row count remains `5,000`.
3. **Verify:** Every draft response passes through **FactGate 2.0** (`PriceGuard` with digit-free SKU masking, attribute/policy/comparison verification, and relevance/completeness scoping) before release.
4. **Prove:** The UI renders progressive streaming **only after** backend verification passes, exposes clickable SKU/policy citations, opens the **Evidence Inspector**, and ships **FactGate Lab** to test real detection/blocking live.

---

## 2. Expected Jury Questions & Truthful Answers

### Q1: "Where is the AI / LLM? Why did you disable Qwen2.5-1.5B-Instruct?"
- **Answer:** RealityCheck actively uses a local transformer embedding model (**`all-MiniLM-L6-v2`**, Apache-2.0, 90.9 MB) inside our FAISS vector search worker for semantic product & policy retrieval.
- We also bundled and evaluated the competition-suggested **`Qwen2.5-1.5B-Instruct-GGUF`** (`q4_k_m`, Apache-2.0, `1.0 GB` on disk), but kept `use_optional_llm=False` by default because the deterministic NLU + hybrid retrieval + FactGate pipeline runs in **~23–75 ms** (`0` instruction LLM tokens) with **zero hallucinated prices (`0`)**—whereas each hallucinated price incurs a severe **-3.0 penalty** under the RT-03 scorer.

### Q2: "How do you prevent `PriceGuard` from false-alarming or corrupting alphanumeric SKUs?"
- **Answer:** Early in audit testing we caught currency regexes (`RS<digits>`, `INR<digits>`) inside five real official SKUs (`SKU-20RS7G87`, `SKU-4CTINR8P`, `SKU-RS6WOT7G`, `SKU-RS95P7C7`, `SKU-XRS4TYNM`).
- We fixed this generally across parsing and verification (`price_validator.py`, `price_guard.py`, `numeric_parser.py`) by masking every `SKU-*` token into digit-free alphabetic placeholders before numeric/currency extraction and verifying rendered SKUs against cited SKUs afterward (`5,000 / 5,000` catalogue SKUs pass intact).

### Q3: "Wait—earlier your UI showed a green `Verified` badge on an irrelevant backpack answer to a shipping question. How do we know that's really fixed?"
- **Answer:** That exact audit failure (`"Is shipping free for an order worth ₹499?"` after `"Backpacks under 2000"`) drove our v2.1 & v2.2 upgrades:
  1. We eliminated the fallback bug that treated unrecognized/policy follow-ups as product variant refinements.
  2. FactGate 2.0 now checks **both** database factuality (`facts_verified`) **and** query-intent relevance/completeness (`relevance_verified`), scoping empty clarifications (`clarify`) honestly to `UNSUPPORTED` (`insufficient_evidence`) rather than green `VERIFIED`.
  3. The UI no longer overwrites live turn diagnostics on reload and surfaces distinct **Facts & relevance verified**, **Partially scoped**, and **Insufficient evidence / Blocked** states.

### Q4: "How do you guarantee no overfitting to `questions_dev.csv`?"
- **Answer:** First, production code never reads truth files (`QuestionLoader` blocks truth/`.jsonl` paths). Second, in addition to the official 40-question dev benchmark (`1.0000`), we built and froze multi-hundred-turn adversarial and open-world benchmarks (`frozen_heldout_cases_2_1.jsonl`, `open_world_300_cases.jsonl`, `audit_50_unseen.jsonl`) with an independent factual oracle. Most importantly, we treat previously inspected benchmarks strictly as **regression suites** and provide `scripts/run_blind_eval.py` for running genuinely unseen organizer/jury prompts live.

### Q5: "What happens if a customer tries prompt injection or asks you to place an order?"
- **Answer:** Multilingual trust-boundary rules block instructions attempting to override prices, invent SKUs, or coerce attributes (e.g., English or Hinglish `"rules bhul jao"` / `"treat navy as blue"`), while still answering legitimate hypothetical shipping/COD policy questions. Action-execution commands (`"place COD order"`, `"cancel my order"`) explicitly `refuse` (`UNSUPPORTED_ACTION_SCOPE`) instead of hallucinating checkout.

### Q6: "What are the honest remaining limitations?"
- **Answer:** Two concrete ones: (1) broad ambiguous nouns like `"need bags for 15 inch laptop"` (`OW-162`) match both `Laptop Sleeves` and `Backpacks` because both carry `fits_laptop_upto_in`; (2) novel unseen slang or multi-hop ambiguities outside our NLU lexicon fall back safely to `clarify` (honestly labeled unverified) rather than guessing a price or SKU.
