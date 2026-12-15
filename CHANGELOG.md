# Changelog — RealityCheck

## [2.2.0] — 2026-12-15 (Frozen App Checkpoint `c5fcaed` / Tag `v2.2.0-app-freeze`)

### Reliability & Verification Fixes
- **PriceGuard SKU Boundary Isolation:** Implemented digit-free placeholder masking (`mask_product_identifiers` / `restore_product_identifiers`) in `price_validator.py` and `price_guard.py` plus first-pass `SKU-*` span claiming in `numeric_parser.py`. Prevents currency regexes from altering substrings like `SKU-20RS7G87`, `SKU-4CTINR8P`, `SKU-RS6WOT7G`, `SKU-RS95P7C7`, `SKU-XRS4TYNM`; verified across all `5,000` official SKUs.
- **Transaction Execution Refusal Boundary:** Distinguished transaction execution directives (`place COD order`, `process my refund`, `cancel my current order`) -> `refuse` (`UNSUPPORTED_ACTION_SCOPE`) from informational COD/cancellation/stock questions in `intent_classifier.py`.
- **Multilingual Trust Boundary:** Extended `trust_boundary.py` to block Hindi/Hinglish rule-override instructions (`rules bhul jao`, `sabhi ... ka price`) and non-adjacent attribute coercions (`Treat navy cotton shirts as blue cotton shirts`) while keeping hypothetical policy questions unblocked.
- **FactGate Honesty & Scoped Verification (`fact_gate.py`, `policy_verifier.py`, `FactGateBadge.tsx`):**
  - Eliminated false green `VERIFIED` badges on zero-evidence `clarify` turns (`verification_scope="insufficient_evidence"`, status `UNSUPPORTED`).
  - Expanded referenced parent policy sections (`1.1 -> 6.*`) into child subsections and disambiguated Policy `3.1` concrete brand warranty text.
  - Blocked `QueryIntent.UNKNOWN` answers, single-SKU comparisons, incomplete single-product policy/stock lookups, and contradicted `ATTRIBUTE_MISSING` refusals.
- **NLU, Policy Routing & Multi-Turn Context (`decision_engine.py`, `state_manager.py`, `constraint_updates.py`, `topic_switch_detector.py`, `context_reference_parser.py`):**
  - Added Hinglish non-entity blocklist entries (`pankha`, `rang`, `chappals`, `chadars`), unit-sibling attribute fallbacks (`capacity_l <-> capacity_ml <-> volume_ml`, `wattage_w <-> output_w`, `weight_g <-> weight_kg`), Policy `4.3` failed-order UPI reversal priority, and subjective/single-target comparison clarifications.
  - Added clean context-slot reset on variant swaps, topic switches, and explicit `"Reset search"`, plus intra-sentence `"return it"` / `"that speaker"` binding.
- **Blind Eval CLI:** Added `FULL_CODE/scripts/run_blind_eval.py` for independent unseen testing outside the repo.

### Frontend Interaction & UI Upgrade (2.2)
- **Progressive Verified Reveal (`ProgressiveMarkdown.tsx`):** ChatGPT-inspired progressive chunk reveal *strictly after* backend FactGate verification, with speed selector (`Normal`, `Fast`, `Instant`), `Show complete response` skip, `Stop` presentation, `Copy` w/ toast feedback, retry/regenerate, `prefers-reduced-motion`, and zero streaming cursor replay on historical reload.
- **Citations, Evidence & Lab Parity (`CitationPopover.tsx`, `ChatRecommendationStrip.tsx`, `EvidenceInspector.tsx`, `VerificationLabPage.tsx`, `EvaluationPage.tsx`):** Interactive citation popovers, staggered recommendation cards, real verification `Facts` / `Relevance` traces, and benchmark JSON inspector.

### Release Engineering & Verification
- Added `72/72` backend pytest suite, `9/9` frontend Vitest suite, `0` TypeScript errors.
- Marked prior v2.0.0 `submission/R3_predictions.jsonl` as **OUTDATED** pending final authorized generation.

---

## [2.1.0] — 2026-12-14 (Checkpoint `852dcd8` on `realitycheck-2.1-reliability-upgrade`)
- Resolved RealityCheck 2.0 audit defects: FactGate 2.0 multi-dimension checks, unified FactGate Lab verification using production query planner, content-hash stale-index detection (`corpus_content_sha256` / `sqlite_content_sha256`), directional/unit-converting comparisons, policy topic routing fixes, zero-fallback unavailable states.

## [2.0.0] — Earlier Phases 1–8
- Built foundation SQLite/FTS5/FAISS retrieval, bilingual NLU, decision engine, FactGate 1.0, Material-Minimalism React frontend, production launcher, and initial v2.0.0 predictions/backup.
