# RealityCheck 2.3 — UI/UX Refinement & Evidence Integrity Report

**Branch:** `realitycheck-2.3-ui-evidence` (preserving RealityCheck 2.2 release at `0e73014` / `v2.2.0-release` and `c5fcaed` / `v2.2.0-app-freeze`)  
**Competition:** ZENITH’26 · RT-03 / R3 (*The Conversational Shopping Assistant That Doesn't Lie*)  
**Official Competition Files:** `12/12` preserved unchanged  
**Submission Archive (`submission/R3_predictions.jsonl`):** Preserved unchanged (still marked outdated from v2.0.0; not regenerated without authorization)  
**Optional Qwen Config:** Default `use_optional_llm=False` preserved (`0` instruction LLM tokens)

---

## 1. Root Cause of the Evidence Mismatch (`Show in stock Wireless Earbuds under ₹2,000`)

Inspection of persisted conversation `C-1174FD3F26`, backend NLU/dialogue modules, and frontend state revealed a **compound backend + frontend root cause** behind the live screenshot mismatch (`SKU-YCZ54RNA, SKU-63COSU5W, SKU-BVN1QOJ2, SKU-585URL55, SKU-YUWZQWCU` in chat vs `SKU-VSON1TNH, SKU-HHYR4CYN, SKU-I5NKIDFT, SKU-GWWU9236, SKU-IFJ4CWWK` in Evidence Inspector showing `Facts Verified` and `Relevance Verified`):

1. **Backend Non-Shopping Follow-Up Inheritance Leak:**
   - In `C-1174FD3F26`, Turn 1 (`Q-1FAD373D21`) answered `"Show in stock Wireless Earbuds under ₹2,000"` with `SKU-YCZ54RNA`, `SKU-63COSU5W`, `SKU-BVN1QOJ2`, `SKU-585URL55`, `SKU-YUWZQWCU`.
   - Turn 2 (`Q-A5D7CF3E07`) sent `"hi"`. Because `ContextReferenceParser.parse_and_merge` copied `prior_c.sub_category='Wireless Earbuds'` and `prior_c.max_price_inr=2000` even when the turn had **zero** categories, entities, constraints, requested facts, policy topics, or context references (and not awaiting clarification), `IntentClassifier` promoted `"hi"` to `FOLLOW_UP` + `PRODUCT_SEARCH`, and `ConstraintUpdateEngine` re-executed search with semantic vector `"hi"`—returning `SKU-VSON1TNH`..`SKU-IFJ4CWWK` and stamping them `VERIFIED`.
2. **Frontend Unscoped Selection & Missing Consistency Guard:**
   - `AssistantPage` kept a single untagged `selectedTurn` state (`setSelectedTurn(mapped[mapped.length - 1])`), did not bind evidence to `(conversationId, messageId, responseId)`, kept `inspectorOpen: true` by default, left `selectedCitation` stale across switches, lacked epoch guards on delayed async `createConversation` / `sendChatTurn` / `getConversationMessages` fetches, and displayed no turn/query identity inside `EvidenceInspector`.
   - Neither `FactGateBadge` nor `EvidenceInspector` verified whether rendered SKU tokens, `cited_product_ids`, `response_id`, and `verification.claim_results` agreed.

### Implemented Fixes
- **Backend ([context_reference_parser.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/context_reference_parser.py), [query_planner.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/query_planner.py), [constraint_updates.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/constraint_updates.py), [state_manager.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/state_manager.py)):** Blocked silent constraint inheritance on empty/chitchat turns and added a dedicated conversational intent layer ([conversational_intent.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/conversational_intent.py), [conversational_answers.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/response/conversational_answers.py)) covering 13 internal intents (`GREETING`, `FAREWELL`, `GRATITUDE`, `ACKNOWLEDGEMENT`, `SMALL_TALK`, `ASSISTANT_IDENTITY`, `CAPABILITY_QUERY`, `HELP_REQUEST`, `APOLOGY`, `USER_FEEDBACK`, `GENERAL_OUT_OF_SCOPE`, `SHOPPING_QUERY`, `CONTEXTUAL_FOLLOW_UP`), mixed-intent opener stripping (`"Hi, show me headphones under ₹2,000"`, `"Thanks, now show cheaper ones"`), active clarification distinction (`yes`/`no`/`okay`/`the first one`/`👍` when clarification is pending vs standalone acknowledgements), retrieval bypass on pure social turns (`retrieval_latency_ms = 0.0`), and background context preservation (`Running shoes under ₹3,000` -> `Thanks.` -> `Only black ones`).
- **Immutable IDs & Recommendation vs Supporting Separation ([shopping_assistant.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/services/shopping_assistant.py), [contracts.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/contracts.py), [verification.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/schemas/verification.py), [fact_gate.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/verification/fact_gate.py)):** Added immutable `message_id` and `response_id`, separated `recommended_product_ids` from `supporting_product_ids` without altering official `SubmissionRecord` keys, added FactGate `10b` response/evidence SKU consistency blocking, added `VerificationStatus.NOT_APPLICABLE` (`verification_scope="conversational"`, `facts_verified=False`) on pure conversational responses (blocking immediately if any SKU or currency leaks), and scoped uncited safety/unsupported refusals to `UNSUPPORTED` instead of `VERIFIED`.
- **Frontend Synchronization Guard ([evidenceSync.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/lib/evidenceSync.ts), [AssistantPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/AssistantPage.tsx), [EvidenceInspector.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/EvidenceInspector.tsx), [FactGateBadge.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/FactGateBadge.tsx), [useUIStore.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/store/useUIStore.ts)):** Bound every turn & citation strictly to `(conversationId, messageId, responseId)`, defaulted `inspectorOpen` to `false` until clicking **View Evidence** or a citation, guarded async calls with `requestEpochRef` + abort controllers, separated Recommended vs Supporting vs Policy sources, added human-readable attribute labels/units (`utils.ts`), collapsed Technical Diagnostics/raw JSON, suppressed green Verified badges (`Evidence mismatch`) whenever response and evidence disagree, rendered pure conversational replies cleanly without factual badges, latency clutter, or **View Evidence** chrome, and cleared `EvidenceInspector` state on conversational turns.

---

## 2. Exact Files Modified & Added

### Backend
- [FULL_CODE/backend/app/conversation/contracts.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/contracts.py)
- [FULL_CODE/backend/app/conversation/constraint_updates.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/constraint_updates.py)
- [FULL_CODE/backend/app/conversation/state_manager.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/conversation/state_manager.py)
- [FULL_CODE/backend/app/decision/reason_codes.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/decision/reason_codes.py)
- [FULL_CODE/backend/app/decision/decision_engine.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/decision/decision_engine.py)
- [FULL_CODE/backend/app/intelligence/contracts.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/contracts.py)
- [FULL_CODE/backend/app/intelligence/conversational_intent.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/conversational_intent.py) (New)
- [FULL_CODE/backend/app/intelligence/context_reference_parser.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/context_reference_parser.py)
- [FULL_CODE/backend/app/intelligence/query_planner.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/intelligence/query_planner.py)
- [FULL_CODE/backend/app/response/conversational_answers.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/response/conversational_answers.py) (New)
- [FULL_CODE/backend/app/response/response_builder.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/response/response_builder.py)
- [FULL_CODE/backend/app/schemas/verification.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/schemas/verification.py)
- [FULL_CODE/backend/app/services/shopping_assistant.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/services/shopping_assistant.py)
- [FULL_CODE/backend/app/verification/fact_gate.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/app/verification/fact_gate.py)
- Added regression suites: [FULL_CODE/backend/tests/test_evidence_integrity_2_3.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/tests/test_evidence_integrity_2_3.py), [FULL_CODE/backend/tests/test_conversational_intelligence_2_3.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/backend/tests/test_conversational_intelligence_2_3.py) (122 conversational test cases)

### Frontend
- [FULL_CODE/frontend/src/index.css](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/index.css) (Semantic CSS tokens `#FAF9F6`/`#141414`/`#967052`/`#C5A384` + typography scale classes)
- [FULL_CODE/frontend/src/lib/evidenceSync.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/lib/evidenceSync.ts) (New response-evidence consistency guard)
- [FULL_CODE/frontend/src/lib/utils.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/lib/utils.ts) (`formatAttributeLabel` + units)
- [FULL_CODE/frontend/src/lib/motion.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/lib/motion.ts)
- [FULL_CODE/frontend/src/api/types.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/api/types.ts)
- [FULL_CODE/frontend/src/store/useUIStore.ts](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/store/useUIStore.ts)
- [FULL_CODE/frontend/src/components/Layout.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/Layout.tsx) (Grouped **Verification & Lab** menu)
- [FULL_CODE/frontend/src/components/FactGateBadge.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/FactGateBadge.tsx)
- [FULL_CODE/frontend/src/components/ChatRecommendationStrip.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/ChatRecommendationStrip.tsx) (Canonical card presentation w/ specs, rating, price, View/Compare/Cite)
- [FULL_CODE/frontend/src/components/CategoryIllustration.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/CategoryIllustration.tsx) (Compact mode fixing clipped `"Illustrative"` text in small thumbnails)
- [FULL_CODE/frontend/src/components/EvidenceInspector.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/EvidenceInspector.tsx)
- [FULL_CODE/frontend/src/components/ProductCard.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/components/ProductCard.tsx)
- [FULL_CODE/frontend/src/pages/AssistantPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/AssistantPage.tsx) (Collapsible `252px` sidebar w/ search + inline rename/delete, centered conversation column, eliminated duplicate product bullet lists, ChatGPT-style sticky composer w/ `ArrowUp` send button)
- [FULL_CODE/frontend/src/pages/HomePage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/HomePage.tsx), [CataloguePage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/CataloguePage.tsx), [ProductDetailPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/ProductDetailPage.tsx), [ComparePage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/ComparePage.tsx), [PoliciesPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/PoliciesPage.tsx), [EvaluationPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/EvaluationPage.tsx), [VerificationLabPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/VerificationLabPage.tsx), [SystemStatusPage.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/pages/SystemStatusPage.tsx)
- [FULL_CODE/frontend/src/test/app.test.tsx](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/src/test/app.test.tsx)
- Added E2E visual & 6-width test: [FULL_CODE/frontend/e2e_realitycheck_2_3.mjs](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/frontend/e2e_realitycheck_2_3.mjs)

---

## 3. Screenshots (Before vs After, Desktop & Mobile, Light & Dark)

### Prior RealityCheck UI Screenshots
- Discover (Light): [01_homepage_light.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/01_homepage_light.png)
- Assistant + Evidence (Light): [09_assistant_answer_evidence.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/09_assistant_answer_evidence.png)
- Assistant Mobile (375px): [10_assistant_mobile_375.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/10_assistant_mobile_375.png)
- System Status Desktop: [08_system_status.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/08_system_status.png)

### RealityCheck 2.3 Redesigned Production Screenshots
- Discover Light (1440px): [2_3_01_discover_light_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_01_discover_light_1440.png)
- Discover Dark (1440px): [2_3_02_discover_dark_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_02_discover_dark_1440.png)
- Assistant + Bound Evidence Inspector Light (1440px): [2_3_03_assistant_inspector_light_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_03_assistant_inspector_light_1440.png)
- Assistant + Bound Evidence Inspector Dark (1440px): [2_3_04_assistant_dark_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_04_assistant_dark_1440.png)
- FactGate Lab (1440px): [2_3_05_factgate_lab_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_05_factgate_lab_1440.png)
- EvalLab (1440px): [2_3_06_evallab_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_06_evallab_1440.png)
- System Status Desktop (1440px): [2_3_07_system_status_1440.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_07_system_status_1440.png)
- Assistant Mobile (375px): [2_3_08_assistant_mobile_375.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_08_assistant_mobile_375.png)
- System Status Mobile (375px, 0 overflow fixed): [2_3_09_system_mobile_375.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_09_system_mobile_375.png)
- Assistant Conversational Greeting (`hi` after earbuds, zero badge/cards): [2_3_10_assistant_greeting_natural.png](file:///Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots/2_3_10_assistant_greeting_natural.png)

---

## 4. Verification & Evaluation Results

| Verification Check | Scope & Outcome |
|---|---|
| **Backend Automated Suite (`pytest`)** | **`197 passed`** in `39.79s` (`75` existing + `122` conversational intelligence & safety regression tests) |
| **Frontend Automated Suite (`vitest`)** | **`12 passed`** in `1.32s` (`npx tsc -b` `0` errors; production Vite build cleanly generated) |
| **Evidence Integrity & Conversational Greeting Reproduction (`Show in stock Wireless Earbuds under ₹2,000` -> `hi` -> `more`)** | Passed end-to-end in backend pytest AND live offline Chromium browser: Turn 1 cites & inspects `SKU-YCZ54RNA..SKU-YUWZQWCU`; Turn 2 `"hi"` replies as natural `GREETING` (`NOT_APPLICABLE` / `conversational` scope, `0.0 ms` retrieval, zero cards/badges/`View Evidence`); Turn 3 `"more"` returns fresh earbuds cleanly |
| **Official Development Evaluation (`evaluate.py` on `questions_dev.csv`, `n=40`)** | **Primary Score: `1.0000`** · Action accuracy `1.000` · Groundedness `1.000` · Helpfulness `1.000` · **Hallucinated prices: `0`** · Tokens: `0.0 / 0.0` (latency `200.8 ms` mean / `128.94 ms` P95 on cold-model batch run) |
| **Offline Production Build + Multi-Width Playwright (`e2e_realitycheck_2_3.mjs`)** | **PASS (`54/54` route × viewport checks)** across widths **`320`, `375`, `768`, `1024`, `1440`, `1920`px** × all 9 routes: `0 px` max horizontal overflow, `0` external requests, `0` console errors, `0` page errors |
| **Prestart Readiness (`check_readiness.py --prestart`)** | `READINESS CHECK PASSED` (`12/12` official competition checksums intact; `submission/R3_predictions.jsonl` SHA-256 `4885342bcecd1a84b9a40606c981cf2d97869d0213c25de894257fcad9ef7846` unchanged) |

---

## 5. Remaining Limitations
1. **Known `OW-162` Category Ambiguity:** `"need bags for 15 inch laptop"` can retrieve `Laptop Sleeves` instead of `Backpacks` because both subcategories carry `fits_laptop_upto_in` (`>= 15`).
2. **Regression vs Blind Evaluation:** Stored benchmarks (`questions_dev.csv`, `frozen_heldout_cases_2_1.jsonl`, `open_world_300_cases.jsonl`, `audit_50_unseen.jsonl`) remain regression suites; genuinely unseen tests should be run independently via [run_blind_eval.py](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/FULL_CODE/scripts/run_blind_eval.py).
3. **Submission Regeneration Deferred:** [submission/R3_predictions.jsonl](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/submission/R3_predictions.jsonl) remains untouched from v2.0.0 (`OUTDATED_FROM_RELEASE_2_0`) pending explicit authorization.
