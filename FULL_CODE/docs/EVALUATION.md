# Evaluation & Integrity Summary — RealityCheck 2.0

## 1. Official Development Set (`data/questions_dev.csv`, `n=40`, unchanged `evaluate.py`)
| Configuration | Primary Score | Action Acc | Grounded | Helpful | Hallucinated Prices | Mean Latency | Tokens |
|---|---|---|---|---|---|---|---|
| Official Baseline (`baseline/baseline.py`) | `0.7315` | `0.825` | `0.8485` | `0.7737` | `0` | `2.66 ms` | `0/0` |
| RealityCheck Phase 4 | `1.0000` | `1.000` | `1.0000` | `1.0000` | `0` | `67.66 ms` | `0/0` |
| RealityCheck Final (`Phase 8`) | **`1.0000`** | **`1.000`** | **`1.0000`** | **`1.0000`** | **`0`** | `75.84 ms` (cold+warm) | `0/0` |

Note: `n=40` development score is a regression verification benchmark, not a hidden-test prediction.

## 2. Independent Oracle Generalization, Robustness & Stress Suites (Developer-Authored)
- **Phase 6 Generalization Benchmark (`evaluation/phase6_generalization_cases.jsonl`, `n=150`):** `150/150` (`100.00%`), `0` hallucinated prices, `0` constraint violations, warm mean `62.44 ms`, P50 `55.25 ms`, P95 `97.79 ms`, FactGate `0.645 ms`, peak `tracemalloc` `292.49 MB`.
- **Phase 6 Multi-Turn Robustness:** `12/12` conversations (`26/26` turns), reset + 4-thread concurrency verified.
- **Phase 4 Decision & Multi-Turn Benchmarks:** `130/130` decision cases (`0%` over-refusal), `28/28` conversations (`68/68` turns).
- **PriceGuard Stress (`n=12`):** `12/12` detected (`8` repaired, `4` blocked, `0` escaped).
- **Automated Tests:** Backend **`63/63`** (`pytest backend/tests`), Frontend **`5/5`** (`vitest run`), Playwright same-origin offline E2E **passed**, TypeScript **`0` errors**.
- **Official Submission Audit (`submission/R3_predictions.jsonl`, `150` test questions):** Schema valid (`True`), Independent Factual Oracle integrity (`150/150` passed, `0` hallucinated prices, `0` invalid citations), actions `81 answer / 35 clarify / 34 refuse`, mean/P95 latency `43.93 / 43.58 ms`, `0` tokens.
