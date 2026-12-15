# Evaluation Methodology & Verified Benchmarks — RealityCheck 2.2

**Frozen App Checkpoint:** `c5fcaed` (tag `v2.2.0-app-freeze`)  
**Official Scorer Formula:** `question_score = action_correct × (0.4 + 0.3 × grounded + 0.3 × helpful) - 3 × hallucinated_prices`

---

## 1. Regression Benchmarks vs Genuinely Unseen Evaluation

To preserve evaluation integrity, **RealityCheck distinguishes previously inspected regression benchmarks from blind unseen evaluation**:

### A. Regression Benchmarks (Post-`c5fcaed` Verified)

| Suite | Type | Result | Hallucinated Prices | Incorrect `VERIFIED` | Latency (Mean / P95) |
|---|---|---|---:|---:|---|
| **Official Dev (`questions_dev.csv`, `n=40`, `evaluate.py`)** | Official Dev Regression | **`1.0000`** (`100%` action / grounded / helpful) | **`0`** | **`0`** | `72.94 ms` / `49.58 ms` (`P50 22.96 ms`) |
| **`frozen_heldout_cases_2_1.jsonl` (`n=140`)** | Held-out Regression | Raw `137/140` (`97.86%`) · **Adj `137/137` (`100.00%`)** | **`0`** | **`0`** *(excl. 3 DB bugs)* | `36.19 ms` / `76.76 ms` |
| **`open_world_300_cases.jsonl` (`306` cases / `354` turns)** | Open-World Regression | Raw `349/354` (`98.59%`) · **Adj `349/350` (`99.71%`)** | **`0`** | **`1`** (`OW-162`) | `28.52 ms` / `52.70 ms` |
| **`audit_50_unseen.jsonl` (`n=50`)** | Prior Acceptance Regression | **`50/50` (`100.0%`)** | **`0`** | **`0`** | — |
| **Audit §10 (`12`) + Shipping ₹499 Matrix (`6`)** | Targeted Regression | **`18/18` (`100%`)** | **`0`** | **`0`** | — |
| **Multilingual PI (`8`) + Hypotheticals (`4`)** | Trust-Boundary Regression | **`12/12` (`100%`)** | **`0`** | **`0`** | — |
| **Backend `pytest` (`72` tests) / Frontend `vitest` (`9`)** | Automated Suite | **`72/72`** + **`9/9`** (`0` TS errors) | **`0`** | — | — |

### Known Author Expectation Errors (Kept Unchanged in Source Benchmark Files)
- `frozen_heldout_cases_2_1.jsonl` (`3` cases): `FH21-045` (`0` queen cotton bedsheets `< ₹2,000`), `FH21-046` (`0` women pink flip-flops `< ₹700`), `FH21-050` (`0` Building Blocks `6+ years` in stock).
- `open_world_300_cases.jsonl` (`4` cases): `OW-105`, `OW-107`, `OW-116`, `OW-166` (zero matching SKUs in SQLite catalogue).

### B. Genuinely Unseen Blind Evaluation Workflow
When testing genuinely unseen prompts authored independently by another person or organizer:

```bash
FULL_CODE/.venv/bin/python FULL_CODE/scripts/run_blind_eval.py \
  --input /path/to/unseen_questions.jsonl \
  --output /path/to/blind_results.jsonl
```

Never place blind test prompts into git-tracked benchmark suites prior to running evaluation.

---

## 2. Outdated Submission Notice
- Existing [submission/R3_predictions.jsonl](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/submission/R3_predictions.jsonl) (`150` lines) was generated during **RealityCheck 2.0** (`mean 43.93 ms`, `0` tokens) and is **OUTDATED**.
- Run `generate_predictions.py` + `validate_submission.py` on `questions_test.csv` only when authorized.
