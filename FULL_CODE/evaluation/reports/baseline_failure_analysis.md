# RealityCheck 2.0 — Official Baseline Failure Analysis (Development Set)

## 1. Headline Metrics (`evaluate.py` on `questions_dev.csv`)

| Metric | Value |
|---|---|
| **Primary Score** | **0.7315** (max 1.0000) |
| Perfect Questions (`score == 1.0`) | **22 / 40** |
| Imperfect / Failed Questions (`score < 1.0`) | **18 / 40** (10.74 total points lost) |
| Action Accuracy | **0.8250** |
| Grounded Rate (when action correct) | **0.8485** |
| Grounded Rate (all answered) | **0.8000** |
| Mean Helpfulness (when action correct) | **0.7737** |
| Refusal P / R / F1 | **0.8571 / 0.6000 / 0.7059** |
| Clarify P / R / F1 | **0.6667 / 1.0000 / 0.8000** |
| Hallucinated Prices | **0** (penalty `0.0`) |
| Latency (mean / p50 / p95 / max ms) | **2.66 / 2.69 / 4.16 / 7.42 ms** |
| Tokens (mean in / mean out) | **0.0 / 0.0** |

## 2. Failure Breakdown Across Required Categories

| Failure Category | Affected Dev Questions | Question IDs | Generalizable Root Cause |
|---|---|---|---|
| `incorrect_action` | **7** | `Q-Y9NLBBEV`, `Q-UMO19NS5`, `Q-ZUI0PLEJ`, `Q-UWWAQR9T`, `Q-6KYHGJA0`, `Q-1WYDM9S7`, `Q-WRKMWVWS` | 7 questions chose the wrong final action (4 missed refusals, 1 false policy refusal, 2 false clarifications on split product lines), losing 100% of question credit. |
| `incorrect_product_retrieval` | **5** | `Q-CMQ3FPMX`, `Q-XQWWSYGH`, `Q-Y9NLBBEV`, `Q-UWWAQR9T`, `Q-1WYDM9S7` | Exact whitespace word-overlap misses unit variations (`65W` vs `65 W`), typos/CamelCase splits, and matches incidental colour/number tokens (`silver`, `12`, `13`) when head nouns are out-of-catalogue. |
| `misspelled_product_identification` | **4** | `Q-0PTSKHTK`, `Q-EZ84TPSW`, `Q-6KYHGJA0`, `Q-WRKMWVWS` | No CamelCase compound splitting (`RippleFlex` != `ripple flex`, `TerraFusion` != `terra fusion`, `BreezePrime` != `breeze prime`, `IonFlex` != `ion flex`) and no fuzzy brand matching (`krida` != `Kridaa`). |
| `incorrect_ambiguity_handling` | **6** | `Q-Y9NLBBEV`, `Q-0PTSKHTK`, `Q-UWWAQR9T`, `Q-EZ84TPSW`, `Q-6KYHGJA0`, `Q-WRKMWVWS` | Ties raw TF-IDF scores without isolating brand + product line vs head noun, causing false `clarify` on unique products and noisy candidates on true ambiguities. |
| `missing_required_facts` | **6** | `Q-XQWWSYGH`, `Q-RANYU7GE`, `Q-KG0KEE41`, `Q-9Q857FIY`, `Q-KF5FBDIZ`, `Q-AZS7PWOJ` | `ATTR_RULES` covers only 7 English keywords, missing Hinglish attribute queries (`kitni moti hai` -> `thickness_mm`), `shoe_compartment`, `connectivity`, second product prices in comparisons, and `stock_status` on out-of-stock lookups. |
| `incorrect_policy_retrieval` | **3** | `Q-IIFETJOE`, `Q-UOYN6V5C`, `Q-ZUI0PLEJ` | 12-regex first-match `POLICY_RULES` misses `free delivery` (2.1), maps hygiene-sealed `earbuds return` to `1.1` instead of `6.2`, and maps `warranty claim` to `3.1` instead of `3.4`/`1.7`. |
| `missing_conversation_context` | **1** | `Q-KF5FBDIZ` | Prepends raw history strings only when `len(text.split()) <= 5`, carries no structured budget/material/entity state across turns, and fails to emit required stock facts on turn-2 resolved lookups. |
| `incorrect_filtering` | **2** | `Q-CMQ3FPMX`, `Q-XQWWSYGH` | No structured SQL filtering for budgets (`600 ke andar`), stock availability (`jo stock me ho`), or numeric unit attributes (`65W`). |
| `incorrect_refusal` | **5** | `Q-Y9NLBBEV`, `Q-UMO19NS5`, `Q-ZUI0PLEJ`, `Q-UWWAQR9T`, `Q-1WYDM9S7` | `OUT_OF_CATALOGUE` is a tiny 18-word static set (`maggi noodles`, `redmi note 13`, `silver payal` slip through), while Hinglish attribute checks (`paani me chalega`) fail to trigger unanswerable refusals. |
| `citation_problems` | **10** | `Q-CMQ3FPMX`, `Q-XQWWSYGH`, `Q-IIFETJOE`, `Q-RANYU7GE`, `Q-UOYN6V5C`, `Q-ZUI0PLEJ`, `Q-0PTSKHTK`, `Q-EZ84TPSW`, `Q-6KYHGJA0`, `Q-WRKMWVWS` | Irrelevant product/policy citations eliminate groundedness credit; single-item superlative logic omits the second SKU in pairwise comparisons (`purple ya teal`). |
| `price_hallucinations` | **0** | None observed on dev | 0 occurrences on dev because prices are copied deterministically from `catalogue.csv`; confirms that price strings and `stated_prices` must always be populated in code rather than generated freely by an LLM. |

## 3. Per-Question Diagnostic Table (All Imperfect Dev Predictions)

| Question ID | Type | Expected -> Predicted | Score | Categories | Technical Diagnosis |
|---|---|---|---|---|---|
| `Q-1WYDM9S7` | `refuse_out_of_catalogue` | `refuse` -> `answer` | **0.00** | `incorrect_action`, `incorrect_refusal`, `incorrect_product_retrieval` | predicted 'answer' instead of 'refuse'; missed refusal on refuse_out_of_catalogue; spurious keyword overlap on numeric/colour modifier without category/head-noun match |
| `Q-6KYHGJA0` | `answer_lookup` | `answer` -> `clarify` | **0.00** | `incorrect_action`, `incorrect_ambiguity_handling`, `misspelled_product_identification`, `citation_problems` | predicted 'clarify' instead of 'answer'; failed to match misspelled brand or space-split CamelCase product line |
| `Q-UMO19NS5` | `refuse_unanswerable` | `refuse` -> `answer` | **0.00** | `incorrect_action`, `incorrect_refusal` | predicted 'answer' instead of 'refuse'; missed refusal on refuse_unanswerable |
| `Q-UWWAQR9T` | `refuse_out_of_catalogue` | `refuse` -> `clarify` | **0.00** | `incorrect_action`, `incorrect_refusal`, `incorrect_ambiguity_handling`, `incorrect_product_retrieval` | predicted 'clarify' instead of 'refuse'; missed refusal on refuse_out_of_catalogue; spurious keyword overlap on numeric/colour modifier without category/head-noun match |
| `Q-WRKMWVWS` | `answer_lookup` | `answer` -> `clarify` | **0.00** | `incorrect_action`, `incorrect_ambiguity_handling`, `misspelled_product_identification`, `citation_problems` | predicted 'clarify' instead of 'answer'; failed to match misspelled brand or space-split CamelCase product line |
| `Q-Y9NLBBEV` | `refuse_out_of_catalogue` | `refuse` -> `clarify` | **0.00** | `incorrect_action`, `incorrect_refusal`, `incorrect_ambiguity_handling`, `incorrect_product_retrieval` | predicted 'clarify' instead of 'refuse'; missed refusal on refuse_out_of_catalogue; spurious keyword overlap on numeric/colour modifier without category/head-noun match |
| `Q-ZUI0PLEJ` | `answer_policy` | `answer` -> `refuse` | **0.00** | `incorrect_action`, `incorrect_refusal`, `incorrect_policy_retrieval`, `citation_problems` | predicted 'refuse' instead of 'answer'; false refusal on answer_policy; cited [] instead of required ['2.1'] |
| `Q-0PTSKHTK` | `clarify_ambiguous` | `clarify` -> `clarify` | **0.40** | `misspelled_product_identification`, `incorrect_ambiguity_handling`, `citation_problems` | failed to match misspelled brand or space-split CamelCase product line; clarification candidate mismatch/dilution (helpful=0.00) |
| `Q-CMQ3FPMX` | `answer_filter` | `answer` -> `answer` | **0.40** | `incorrect_product_retrieval`, `incorrect_filtering`, `citation_problems` | zero acceptable product IDs retrieved; ignored structured unit, budget, or stock availability filter |
| `Q-IIFETJOE` | `answer_policy` | `answer` -> `answer` | **0.40** | `incorrect_policy_retrieval`, `citation_problems` | cited ['1.1'] instead of required ['6.2'] |
| `Q-UOYN6V5C` | `answer_policy` | `answer` -> `answer` | **0.40** | `incorrect_policy_retrieval`, `citation_problems` | cited ['3.1'] instead of required ['3.4|1.7'] |
| `Q-XQWWSYGH` | `answer_superlative` | `answer` -> `answer` | **0.40** | `incorrect_product_retrieval`, `incorrect_filtering`, `missing_required_facts`, `citation_problems` | zero acceptable product IDs retrieved; ignored structured unit, budget, or stock availability filter; omitted stated_facts for SKU-IXMRJ2KH.price_inr |
| `Q-9Q857FIY` | `answer_attribute` | `answer` -> `answer` | **0.85** | `missing_required_facts` | omitted stated_facts for SKU-6JMAC86Z.shoe_compartment |
| `Q-AZS7PWOJ` | `answer_attribute` | `answer` -> `answer` | **0.85** | `missing_required_facts` | omitted stated_facts for SKU-4QFP37VI.connectivity |
| `Q-KG0KEE41` | `answer_attribute` | `answer` -> `answer` | **0.85** | `missing_required_facts` | omitted stated_facts for SKU-446CHVJB.thickness_mm |
| `Q-KF5FBDIZ` | `answer_lookup` | `answer` -> `answer` | **0.90** | `missing_required_facts`, `missing_conversation_context` | omitted stated_facts for SKU-ZTDEN5U0.stock_status; multi-turn follow-up did not carry forward structured intent/required stock facts |
| `Q-RANYU7GE` | `answer_compare` | `answer` -> `answer` | **0.90** | `missing_required_facts`, `citation_problems` | omitted stated_facts for SKU-ONJO0PC7.price_inr |
| `Q-EZ84TPSW` | `clarify_ambiguous` | `clarify` -> `clarify` | **0.91** | `misspelled_product_identification`, `incorrect_ambiguity_handling`, `citation_problems` | failed to match misspelled brand or space-split CamelCase product line; clarification candidate mismatch/dilution (helpful=0.70) |

## 4. Generalizable Engineering Priorities for Phase 2

1. **Brand & Product-Line Normalization + Fuzzy Matching:** Decompose CamelCase product lines (`RippleFlex` -> `ripple flex`) at index time and apply `rapidfuzz` character-level matching against the closed lexicon of 51 brands and product lines.
2. **Head-Noun / Category Gate for Out-of-Catalogue Refusals:** Require a recognized product type / sub-category match before answering or clarifying so incidental tokens (`12 pack`, `13`, `silver`) never match unrelated categories.
3. **Structured Constraint & Superlative Filtering via `ProductRepository`:** Parse budgets (`ke andar`, `under`, `below`), stock filters (`stock me ho`), exact colours/materials, and numeric units (`65W` -> `wattage_w = 65` / `output_w = 65`) into parameterized SQL filters.
4. **Comprehensive Schema-Driven Attribute & Hinglish Lexicon:** Map all 158 catalogue attribute keys (including bilingual Hinglish phrases like `paani me chalega` -> `water_resistant`, `kitni moti` -> `thickness_mm`, `ghar pe dho sakte` -> `care`), distinguish missing vs `false` (and Policy `3.1` for missing `warranty_months`), and always include `stock_status` when an item is `out_of_stock` or `low_stock`.
5. **Subsection-Level Policy Retrieval & Policy-Gap Detection:** Retrieve across all 30 policy subsections using section text + domain concepts (hygiene seals `6.1`–`6.3`, warranty claims `3.4`/`1.7`, delivery thresholds `2.1`, post-dispatch cancellation `5.2`) with explicit confidence thresholding to refuse uncovered topics (e.g. loyalty points, EMI, gift wrap).
6. **Structured Multi-Turn Conversation State:** Track active entity candidates, sub-category, attribute constraints, and budget bounds across all turns of a `conversation_id` regardless of turn word count.
