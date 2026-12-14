# RealityCheck 2.0 — 5-Minute Jury Demonstration Runbook & Presentation Brief

**Brand Tagline:** Shop with certainty.  
**Technical Tagline:** Understand. Retrieve. Verify. Prove.

## 5-Minute Live Demo Flow (`http://127.0.0.1:8000/`)
Start once with `./FULL_CODE/scripts/start_production.sh` (offline same-origin production bundle + warmed FAISS/MiniLM).

1. **0:00–0:45 — Discovery & Catalogue (`/` & `/catalogue`):** Show editorial landing page, live 10-category counts (`5,000` SKUs), server-side filtered catalogue.
2. **0:45–1:45 — Hinglish + Budget + Multi-Turn (`/assistant`):**
   - Ask `"Show Yoga Mats under ₹800"` -> Turn 2: `"Which is cheapest?"` (constraint preserved across turns).
   - Open new chat: `"Cash on delivery kitne rupaye tak available hai?"` -> click `Policy 4.2` citation to open Evidence Inspector (`₹10,000` exact passage).
3. **1:45–2:30 — Clarification & Refusal (`/assistant`):**
   - Ask `"What is the price of Boltek CoralMini keyboard?"` -> `clarify` cites matching variants -> click or type `"black"` -> resolves `SKU-KEANVF3Y`.
   - Ask `"Do you sell iPhone 16 Pro?"` -> grounded `refuse` with zero citations/prices.
4. **2:30–3:45 — Signature FactGate Lab (`/verification`):**
   - Select `SKU-JRA5EIMA` (authoritative `₹549`), inject **Wrong selling price = `9999`** (controlled error injection) -> click **Run FactGate Verification** -> shows PriceGuard repair back to `₹549`, `claims_repaired >= 1`, `verification_latency_ms` (<1 ms).
   - Switch scenario to **Unsupported attribute (`waterproof`)** -> FactGate blocks claim (`claims_blocked >= 1`).
5. **3:45–5:00 — EvalLab & Offline System Status (`/evaluation` & `/system`):**
   - Show EvalLab: Official Dev `1.0000` (`n=40`) vs Baseline `0.7315`, `0` hallucinated prices, PriceGuard stress `12/12` (`0` escaped), `150/150` generalization, warm latency `62.4 ms`, `0` LLM tokens, offline checks `10/10 PASS`.

## Presentation Talking Points
- **Problem:** Retail chatbots hallucinate prices, invent specs, and violate store policy exceptions.
- **Solution:** Deterministic Query Intelligence + SQLite-constrained Hybrid Retrieval (FTS5 + RapidFuzz + offline MiniLM FAISS) + Variant Fact Agreement + FactGate/PriceGuard release gate + Evidence Inspector.
- **Limitations:** 40-question dev set is small; hidden test score unknown until judging; wording uses deterministic templates (`0` LLM tokens).
