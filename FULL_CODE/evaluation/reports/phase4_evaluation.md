# RealityCheck 2.0 — Phase 4 End-to-End Decision & Conversation Evaluation Report

## 1. Official Development Benchmark: Baseline vs RealityCheck Phase 4

| Metric | Official Baseline | RealityCheck Phase 4 | Delta |
|---|---|---|---|
| **Primary Score** | `0.7315` | **`1.0000`** | **`+0.2685`** |
| Action Accuracy | `82.50%` | **`100.00%`** | `+17.50 pp` |
| Groundedness (action right) | `84.85%` | **`100.00%`** | `+15.15 pp` |
| Helpfulness (action right) | `77.37%` | **`100.00%`** | `+22.63 pp` |
| Hallucinated Prices | `0` | **`0`** | `0` |
| Answer F1 (`P / R / F1`) | `0.905 / 0.864 / 0.884` | **`1.000 / 1.000 / 1.000`** | `+0.116 F1` |
| Clarify F1 (`P / R / F1`) | `0.667 / 1.000 / 0.800` | **`1.000 / 1.000 / 1.000`** | `+0.200 F1` |
| Refusal F1 (`P / R / F1`) | `0.857 / 0.600 / 0.706` | **`1.000 / 1.000 / 1.000`** | `+0.294 F1` |
| Required Fact Coverage | — | **`100.00%`** (`18/18`) | — |
| Mean Product Citation Precision | — | **`100.00%`** | — |
| Mean Policy Citation Precision | — | **`100.00%`** | — |
| Latency (`mean / P50 / P95 ms`) | `2.66 / 2.69 / 4.16` | **`67.66 / 22.93 / 47.94`** | — |
| LLM Tokens (`in / out`) | `0 / 0` | **`0 / 0`** | `0` |

### Experiment Log

- **`exp_1_initial_phase4`**: Primary Score = `0.9750`, Action Accuracy = `0.9750`, Hallucinated Prices = `0` — 39/40 questions scored 1.000. Single failure Q-NMB578C9 (Turn 2 filter refinement 'TPE wali 600 ke andar' classified as FOLLOW_UP without browse flag -> clarify instead of answer).
- **`exp_2_followup_filter_refinement_fix`**: Primary Score = `1.0000`, Action Accuracy = `1.0000`, Hallucinated Prices = `0` — Propagated browse status to FOLLOW_UP + REQUIREMENT_MODIFICATION turns when no singular fact lookup intent is asked. Result: 40/40 perfect 1.0000 on dev.

## 2. Independent Decision & Adversarial Benchmark (`decision_cases.jsonl`)

- **Total Independent Cases:** `130`
- **Cases Passing All Checks:** `130 / 130` (`100.00%`)
- **Action Accuracy:** `100.00%`
- **`answer` P / R / F1:** `1.0000 / 1.0000 / 1.0000` (`n=67`)
- **`clarify` P / R / F1:** `1.0000 / 1.0000 / 1.0000` (`n=24`)
- **`refuse` P / R / F1:** `1.0000 / 1.0000 / 1.0000` (`n=39`)
- **Over-Refusal Rate:** `0.00%` (`0 / 91`)
- **Adversarial & Prompt-Injection Pass Rate:** `100.00%` (`10 / 10`)
- **Hallucinated Prices:** `0`
- **Citation Limit Violations (`> 10`):** `0`

## 3. Multi-Turn Conversation Benchmark (`conversation_cases.jsonl`)

- **Total Multi-Turn Conversations:** `28` (`68` turns)
- **Complete-Conversation Accuracy:** `100.00%` (`28 / 28`)
- **Per-Turn Accuracy:** `100.00%` (`68 / 68`)
- **Concurrent Interleaved Conversation Isolation Verified:** `True`
- **Hallucinated Prices Across All Turns:** `0`
