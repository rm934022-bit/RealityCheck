# RealityCheck 2.0 — Phase 2 Retrieval Evaluation & 7-Way Ablation Report

> **Important Note:** All metrics below are **Phase 2 retrieval diagnostics** measured against `questions_dev_truth.jsonl` (40 development questions). They are **not** the official end-to-end `evaluate.py` primary score.

## 1. Cold & Warm Performance Profile

- **Cold Service Initialization + First Hybrid Query:** `2095.59 ms`
- **Warm Hybrid Constrained Query (Mean / P50 / P95):** `16.82 ms` / `16.88 ms` / `26.41 ms`
- **Mandatory Constraint Violations (`7_hybrid_constrained`):** **`0`**

## 2. 7-Way Retrieval Ablation Study (Plus Character 3-Gram Channel)

| System / Ablation Mode | Answer Hit@1 (n=18) | Answer Hit@5 (n=18) | Answer MRR | Answer Prec@5 | Clarify >=2@5 (n=8) | Clarify Prec@5 | Policy Hit@1 (n=4) | OOC Zero-False-Match (n=6) | Violations | Mean / P95 Latency (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| `1_official_baseline_retrieval` | **0.7778** | **0.8889** | **0.8315** | 0.2778 | **0.8750** | 0.6250 | **0.2500** | **0.5000** | 0 | 1.14 / 1.53 |
| `2_exact_matching_only` | **0.2222** | **0.5000** | **0.3799** | 0.1852 | **0.6250** | 0.3500 | **0.0000** | **1.0000** | 0 | 1.25 / 2.73 |
| `3_fts5_lexical_only` | **0.8889** | **0.9444** | **0.9028** | 0.3333 | **1.0000** | 0.6750 | **1.0000** | **0.5000** | 0 | 3.41 / 5.95 |
| `4a_rapidfuzz_only` | **0.8333** | **0.8889** | **0.8667** | 0.3222 | **1.0000** | 0.6750 | **1.0000** | **0.8333** | 0 | 8.82 / 11.24 |
| `4b_char_3gram_only` | **0.8333** | **0.8889** | **0.8690** | 0.2778 | **0.8750** | 0.5250 | **1.0000** | **0.3333** | 0 | 2.38 / 3.52 |
| `5_faiss_semantic_only` | **0.7778** | **0.9444** | **0.8611** | 0.2667 | **0.7500** | 0.4750 | **1.0000** | **0.0000** | 0 | 15.69 / 19.52 |
| `6_hybrid_unconstrained` | **0.8889** | **0.8889** | **0.8958** | 0.3222 | **1.0000** | 0.6750 | **1.0000** | **0.0000** | 0 | 25.39 / 30.64 |
| `7_hybrid_constrained` | **1.0000** | **1.0000** | **1.0000** | 0.9111 | **1.0000** | 1.0000 | **1.0000** | **1.0000** | 0 | 16.82 / 26.41 |

## 3. Detailed Metrics for `7_hybrid_constrained` by Question Subtype

| Question Subtype | Count | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR | Recall@5 | Precision@1 | Precision@5 |
|---|---|---|---|---|---|---|---|---|---|
| `answer_attribute` | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `answer_compare` | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `answer_filter` | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `answer_lookup` | 9 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `answer_superlative` | 2 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.2000 |
| `refuse_unanswerable` | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

## 4. Clarification, Policy & Out-of-Catalogue Gate Summary (`7_hybrid_constrained`)

- **Clarification Candidate Coverage (`n=8`):** Min-2 Candidate Hit@5 = **`1.0000`**, Capped Recall@5 = **`1.0000`**, Full Eligible-Set Recall = **`1.0000`**, Precision@5 = **`1.0000`**
- **Policy Subsection Retrieval (`n=4`):** Hit@1 = **`1.0000`**, Hit@3 = **`1.0000`**, MRR = **`1.0000`**
- **Unsupported-Category Gate (`n=6` OOC, `n=29` in-catalogue):** Recall = **`1.0000`**, Precision = **`1.0000`** (`0` false positives), Zero-False-Product-Match Rate = **`1.0000`**

## 5. Remaining Retrieval Misses in `7_hybrid_constrained`

- **0 retrieval misses** observed on the 40-question development set across product, clarification, and policy retrieval.
