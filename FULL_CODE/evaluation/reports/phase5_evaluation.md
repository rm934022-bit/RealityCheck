# RealityCheck 2.0 — Phase 5 Evaluation Report

## 1. Adversarial Verification Results
- **Part A (Injected Factual Errors — PriceGuard & FactGate):** 12/12 passed
- **Part B (Natural End-to-End Adversarial Queries):** 9/9 passed

## 2. Independent Generalization Benchmark (`generalization_cases.jsonl`)
- **Mode B (Deterministic + FactGate):** 24/24 cases (100.00%), 29/29 turns (100.00%), mean latency 27.53 ms, mean FactGate overhead 0.165 ms, tokens 0/0
- **Mode C (FactGate + Optional Local LLM):** LLM available=False (`Qwen/Qwen2.5-1.5B-Instruct-GGUF`, Apache-2.0); 24/24 cases, tokens 0/0

## 3. Cold-Start vs Warm-Start Latency
- **Cold first query (unwarmed):** 2058.73 ms
- **Explicit `warmup()` duration:** 24.328 ms
- **Post-warmup first query:** 25.911 ms
- **Warm queries mean:** 24.54 ms
