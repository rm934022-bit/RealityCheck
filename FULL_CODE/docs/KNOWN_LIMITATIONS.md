# Known Limitations & Official Compliance Notes

1. **Synthetic Generalization Benchmark Ownership:** The 150-case Phase 6 generalization benchmark (`evaluation/phase6_generalization_cases.jsonl`) was generated directly from `storage/realitycheck.db` and `policy.md` without external human team-member review.
2. **Hidden Test Truth Unavailability:** `questions_test.csv` expected answers are hidden; therefore `submission/R3_predictions.jsonl` is audited for schema compliance and catalogue/policy consistency (`0` hallucinated prices, `0` invalid citations), not hidden-test accuracy.
3. **Documented Phase 3 `IC-144` Mismatch:** `IC-144` ("How do I file a warranty claim if my toaster stopped working?") predicts internal intent `POLICY_QUERY` instead of `PRODUCT_POLICY_QUERY` because `warranty_claim_procedure` (`3.4`) is product-independent; exact policy subsection `3.4` is cited accurately.
4. **Optional Local LLM:** `Qwen/Qwen2.5-1.5B-Instruct-GGUF` weights and `llama-cpp-python` are not bundled locally (`available=False`); wording uses deterministic grounded templates (`0` tokens).
5. **macOS Arm64 Cross-Platform Note:** Tested end-to-end on macOS `arm64` Python `3.13.14` (where FAISS runs inside `faiss_worker.py` to isolate OpenMP). Linux and Windows behavior is documented from cross-platform code paths but not directly executed on those OSes.
6. **Event Name Note (Section 3 Audit):** Official `PACK_README.md` references "TalentAP Mega Hackathon 2026", whereas the project prompt specifies "ZENITH’26". Both refer to the same RT-03 / R3 task.
7. **Staging Archive Name:** Because a team numeric ID string is not supplied in the prompt, the staging zip uses `teamID_R3.zip` as a staging name ready for renaming if required.
