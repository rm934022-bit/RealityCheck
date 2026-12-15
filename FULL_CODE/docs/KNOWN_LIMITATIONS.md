# Known Limitations — RealityCheck 2.2

**Frozen App Checkpoint:** `c5fcaed` (tag `v2.2.0-app-freeze`)

1. **Remaining Open-World Category Ambiguity (`OW-162`):**
   - Query: `"need bags for 15 inch laptop"`.
   - Catalogue structure: Both `Backpacks` and `Laptop Sleeves` contain products carrying the `fits_laptop_upto_in` attribute (`>= 15`). Without explicit mention of `"backpack"` vs `"sleeve"`, retrieval and FactGate accept matching `Laptop Sleeves` even if the human user colloquially meant a backpack (`1` remaining mismatch out of `350` adjudicated open-world turns).
2. **Deterministic NLU Grammar Boundaries:**
   - Unseen regional slang, heavy Hinglish misspellings outside `_TOKEN_VARIATIONS` and RapidFuzz matching bounds, or implicit multi-hop pragmatics beyond active conversation-slot memory safely fall back to `clarify` (`verification_scope="insufficient_evidence"`, accurately marked unverified rather than falsely stamped `VERIFIED`).
3. **Outdated Existing Submission File:**
   - [submission/R3_predictions.jsonl](file:///Users/rajamani/Downloads/R3_Grounded_Shopping_Assistant/submission/R3_predictions.jsonl) (`150` lines) reflects the earlier RealityCheck 2.0 release (`4885342b...`) and must be regenerated via `scripts/generate_predictions.py` when authorized.
4. **Optional Local Instruction LLM (`Qwen2.5-1.5B-Instruct-GGUF`):**
   - Present on disk (`1.0 GB`, Apache-2.0) and verified available for offline loading, but **disabled by default** (`use_optional_llm=False`, `0` LLM tokens) because the deterministic engine + MiniLM/FAISS + FactGate 2.0 achieves higher reliability and lower latency with zero generative hallucination risk.
5. **Narrow-Viewport (`375px`) System Status Table Width:**
   - All core shopping workflows (`/`, `/assistant`, `/catalogue`, `/product/:id`, `/compare`, `/policies`, `/evaluation`, `/verification`) fit cleanly within `375×812` mobile (`0` px overflow); `/system` overflows horizontally (`540 > 375` px) when displaying full `64`-char SHA-256 hashes cleanly on ultra-narrow viewports.
