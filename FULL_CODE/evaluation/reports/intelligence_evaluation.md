# RealityCheck 2.0 — Phase 3 Query Intelligence Evaluation Report

## 1. Benchmark Summary

- **Independent Synthetic Cases Evaluated:** `181`
- **Cases Passing All Checks:** `180 / 181` (`99.45%`)
- **Attribute Registry Keys:** `158`
- **Policy Topic Entries:** `33` (covering `30 / 30` official subsections)

## 2. Core Phase 3 Metrics

| # | Metric | Score | Numerator / Details |
|---|--------|-------|---------------------|
| 1 | Intent classification accuracy | `99.45%` | `180 / 181` (secondary inclusion: `100.00%` on `62`) |
| 2 | Intent macro F1 | `0.9906` | Across `16` intent classes |
| 3 | Requested fact extraction (P / R / F1) | `P=1.0000`, `R=1.0000`, `F1=1.0000` | Exact case match: `100.00%` (`73` cases) |
| 4 | Attribute mapping accuracy | `100.00%` | `48 / 48` items (`100.00%` case-level) |
| 5 | Numeric extraction accuracy | `100.00%` | `22 / 22` items (`100.00%` case-level) |
| 6 | Budget operator accuracy | `100.00%` | `44 / 44` (strict `<`/`>` vs inclusive `<=`/`>=`/`between` + model-number guards) |
| 7 | Negation & exclusion accuracy | `100.00%` | `10 / 10` |
| 8 | Entity resolution accuracy | `100.00%` | `122 / 122` entities (`100.00%` case-level) |
| 9 | Comparison target accuracy | `100.00%` | `12 / 12` |
| 10 | Superlative detection accuracy | `100.00%` | `13 / 13` |
| 11 | Policy topic accuracy | `100.00%` | `17 / 17` |
| 12 | Context reference detection | `Acc=100.00%`, `F1=1.0000` | `P=1.0000`, `R=1.0000` |
| 13 | Unsupported request detection | `Acc=100.00%`, `F1=1.0000` | `P=1.0000`, `R=1.0000`, reason acc: `100.00%` |
| 14 | Parsing latency (warm) | `mean=2.091 ms`, `P50=2.043 ms`, `P95=4.621 ms` | `min=0.136 ms`, `max=7.601 ms` |

## 3. Separate Parsing vs Retrieval Latency (`IntelligenceService.analyze`)

- **Stratified Sample Size:** `31` queries
- **Query Parsing Latency:** mean `2.376 ms` | P95 `4.516 ms`
- **Hybrid Retrieval Latency:** mean `27.655 ms` | P95 `53.079 ms`
- **End-to-End Analyze Latency:** mean `30.038 ms` | P95 `55.803 ms`

## 4. Per-Intent Precision / Recall / F1

| Intent | Support | Precision | Recall | F1 |
|--------|---------|-----------|--------|----|
| `ATTRIBUTE_LOOKUP` | `18` | `1.0000` | `1.0000` | `1.0000` |
| `CLARIFICATION_RESPONSE` | `1` | `1.0000` | `1.0000` | `1.0000` |
| `DISCOUNT_LOOKUP` | `1` | `1.0000` | `1.0000` | `1.0000` |
| `FOLLOW_UP` | `9` | `1.0000` | `1.0000` | `1.0000` |
| `MRP_LOOKUP` | `2` | `1.0000` | `1.0000` | `1.0000` |
| `POLICY_QUERY` | `12` | `0.9231` | `1.0000` | `0.9600` |
| `PRICE_LOOKUP` | `17` | `1.0000` | `1.0000` | `1.0000` |
| `PRODUCT_COMPARISON` | `11` | `1.0000` | `1.0000` | `1.0000` |
| `PRODUCT_LOOKUP` | `1` | `1.0000` | `1.0000` | `1.0000` |
| `PRODUCT_POLICY_QUERY` | `5` | `1.0000` | `0.8000` | `0.8889` |
| `PRODUCT_RECOMMENDATION` | `2` | `1.0000` | `1.0000` | `1.0000` |
| `PRODUCT_SEARCH` | `70` | `1.0000` | `1.0000` | `1.0000` |
| `PRODUCT_SUPERLATIVE` | `12` | `1.0000` | `1.0000` | `1.0000` |
| `STOCK_LOOKUP` | `7` | `1.0000` | `1.0000` | `1.0000` |
| `UNKNOWN` | `1` | `1.0000` | `1.0000` | `1.0000` |
| `UNSUPPORTED_REQUEST` | `12` | `1.0000` | `1.0000` | `1.0000` |

## 5. Category Breakdown

| Category Tag | Passed / Total | Pass Rate |
|--------------|----------------|-----------|
| `alternatives_preferences` | `10 / 10` | `100.00%` |
| `budget_boundaries` | `12 / 12` | `100.00%` |
| `comparisons` | `10 / 10` | `100.00%` |
| `context` | `10 / 10` | `100.00%` |
| `contradictions` | `4 / 4` | `100.00%` |
| `english_lookup` | `12 / 12` | `100.00%` |
| `hindi_devanagari` | `2 / 2` | `100.00%` |
| `hinglish` | `10 / 10` | `100.00%` |
| `informal` | `8 / 8` | `100.00%` |
| `missing_and_ambiguity` | `6 / 6` | `100.00%` |
| `misspellings` | `10 / 10` | `100.00%` |
| `model_numbers` | `8 / 8` | `100.00%` |
| `multi_fact` | `10 / 10` | `100.00%` |
| `negation` | `10 / 10` | `100.00%` |
| `numeric_budgets` | `10 / 10` | `100.00%` |
| `policy` | `15 / 16` | `93.75%` |
| `superlatives` | `10 / 10` | `100.00%` |
| `units_conversions` | `12 / 12` | `100.00%` |
| `unsupported` | `11 / 11` | `100.00%` |

## 6. Observed Discrepancies / Remaining Edge Cases

- `IC-144` (`policy`): `How do I file a warranty claim if my toaster stopped working?` -> `primary_intent: expected=PRODUCT_POLICY_QUERY, got=POLICY_QUERY (sec=[])`
