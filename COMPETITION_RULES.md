# COMPETITION RULES (summary — authoritative sources: `FULL_CODE/docs/PACK_README.md` and `FULL_CODE/evaluate.py`)

ZENITH'26, RT-03 / R3 — *The Conversational Shopping Assistant That Doesn't Lie.* Fictional retailer Saffron Retail Group. All data synthetic.

## Task
Assistant over a fixed 5,000-product catalogue + `policy.md` (8 sections / 30 subsections). Handles English and Hinglish, misspelled brands/product lines, multi-turn conversations. Uses only catalogue + policy. Must run offline when judged. Cite a product ID or policy section for every factual claim. Say "I don't have that" when unsupported. Store does not sell phones, laptops, TVs, groceries, medicines, jewellery, vehicles.

## Actions (only these three)
- `answer` — catalogue/policy contains the answer (incl. grounded "no", options lists, cheapest/most expensive, comparisons).
- `clarify` — shopper refers to ONE product, ≥2 products match, and they differ on what was asked. If matches agree, `answer`. Must cite ≥2 matching candidates.
- `refuse` — out-of-catalogue, unanswerable from catalogue, or policy not covered.

## Data semantics
- `price_inr` = selling price (incl. GST); `mrp_inr` ≥ price; discount = MRP − price. Quote `price_inr`.
- Missing attribute key = unknown (not "no"). Exception: absent `warranty_months` ⇒ no brand warranty (policy **3.1**, cite it).
- Exact matching: blue ≠ navy/teal; cotton ≠ cotton blend; earbuds ≠ earphones. Each colour/size/variant is a separate product. `rating` null when `review_count` = 0. Descriptions are supporting text only.
- `stock_status`: `in_stock`, `low_stock` (orderable), `out_of_stock` (not orderable).

## Submission
Zip `teamID_R3.zip` = a fresh `git clone`: top level only `README.md`, `submission/R3_predictions.jsonl`, `FULL_CODE/`, `.gitignore` (+ LICENSE). `data/`, `models/`, `.env`, `.venv/`, `node_modules/` must be git-ignored; README must say where to put data and how to get models. Do not ignore `submission/`.

One JSON line per test question (150), keys:
`question_id`, `action`, `answer_text`, `cited_product_ids` (list), `cited_policy_sections` (list, e.g. `"1.2"`), `stated_prices` (list of `{product_id, price_inr}`, selling price only), `stated_facts` (optional list of `{product_id, field, value}`, field = exact catalogue column/attribute key; `discount_inr` allowed), `latency_ms` (≥0), `tokens_in`, `tokens_out` (ints ≥0; 0 without an LLM). Format errors ⇒ `evaluate.py` exits 2. Missing IDs score 0. Must report real latency/token usage and declare model licences (MiniLM: Apache-2.0).

## Scoring
```
question_score = action_correct × (0.4 + 0.3×grounded + 0.3×helpful) − 3 × hallucinated_prices
primary_score  = mean over 150 test questions (max 1.0, can be negative)
```
- action_correct: equals expected; exception expected `clarify` but `answer` citing AND correctly pricing ≥2 matches ⇒ 0.5.
- grounded: cites ≥1 needed product/section; all cited IDs/sections exist; no hallucinated price; every `stated_facts` entry is for a cited product, a field it has, and the catalogue value (case-insensitive; booleans true/false/yes/no; rating ±0.05).
- helpful: empty text ⇒ 0; **>10 cited products ⇒ no product/fact/clarify credit**. answer = mean(product credit `hit×(0.5+0.5×precision)`, each required fact, policy credit [exact subsection 1, parent only 0.5, penalty if > required+1 sections]); clarify = needs ≥2 matching candidates, `0.5+0.5×precision`; refuse = 1.
- Hallucinated price (−3 each): stated price for a non-existent/uncited product or value off by >₹0.5; also free-text rupee amounts (`₹`, `Rs`, `INR`, `rupees`, `/-`) not equal to price, MRP or MRP−price of a cited product, a policy amount (when a policy is cited), or a number in the shopper's conversation.
- The score is 20% of judging; other criteria: problem framing 20%, technical soundness 25%, usability 15%, responsibility 15%, demo 5% (needs working chat UI + latency/token report).

## Hidden test mix (approx.)
Answerable ≈45%, clarify ≈20%, out-of-catalogue refuse ≈15%, unanswerable-from-catalogue refuse ≈8%, policy ≈12%. 150 questions incl. 8 multi-turn conversations (21 turns). Test product lines differ from dev.

## Integrity constraints we committed to
Never modify official files; never read dev truth in production code; no hardcoded question IDs/answers; no tuning on test questions; do not exploit scorer weaknesses.

## Official files — SHA-256 (must not change)
```
docs/PACK_README.md        5748876a5a4ce1ab5938f4eecadd7708d296f66c0061296b76f725149d22a768
docs/MODELS.md             2fbeadf9c35592eb4fd893dae6f47560e12d615a1e8735f6e57e01650fffcba1
evaluate.py                5851e37e11acc7e0368e4af23b3b9a400cf28bd167ec81faa0f91d0fc46578df
download_models.py         0b4a830da9a2505b70a03b92d5d6f1963c8e4c7fdbf1c10651c9fb0c12b102b4
sample_submission.jsonl    a35ac646f28e52a52fd257b7c0e8e8407e97b6d3e0319c1bd32e9f0758fba0a5
baseline/baseline.py       f236db4784661eb2fb016308fed0c8a497522e9176c857e3655d257a79eccb1b
data/catalogue.csv         3e1b5532f7cdeeb3bc8fdceb29a8e4eea23e01b3b85e07aa867bda5adfa2943a
data/catalogue.jsonl       575c8f63909650001a1098321118fdd5acd2682f5948cefc702ece8a9a17e2ea
data/policy.md             300e0997b4fbdd03a3d19b46f1324266399b4f513be07fa995648a9f446b53c6
data/questions_dev.csv     7cc88812bf54ff1786f9637fc51a69a88db71d079ec06c082adbd7b9a99ab5ea
data/questions_dev_truth.jsonl cb4ae5d4854442803245c63e1ae72847cf0b5952e297fb7f05aafc0af96b19dc
data/questions_test.csv    07741690f52595e55d8f2d43d3c526367180f5de67ab64675805874ea5216078
```
(paths relative to `FULL_CODE/`; verify with `shasum -a 256`.)
