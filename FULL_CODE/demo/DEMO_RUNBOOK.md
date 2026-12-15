# RealityCheck 2.2 — 5-Minute Live Jury Demonstration Runbook

**Team:** Infinity Matrix · **Competition:** ZENITH’26 RT-03 / R3  
**Taglines:** *Shop with certainty.* · *Understand. Retrieve. Verify. Prove.*  
**Frozen Checkpoint:** `c5fcaed` (Tag `v2.2.0-app-freeze`)

---

## Pre-Demo Setup (30 Seconds Before Jury Arrives)

```bash
# Optional: reset live chat history cleanly without touching authoritative catalogue
rm -f FULL_CODE/storage/conversations.db

# Start verified offline single-origin production build
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ./FULL_CODE/scripts/start_production.sh
# Wait for: "RealityCheck 2.0 is ready (offline, same-origin): http://127.0.0.1:8000/"
```

Open `http://127.0.0.1:8000/` in Google Chrome (`1440×900` or screen-share). Toggle **Normal** presentation speed inside `/assistant`.

---

## Live 5-Minute Script

### Minute 0:00 – 0:45 | Problem Framing & Offline Architecture (`/`)
- Point out the RT-03 penalty structure: every hallucinated price costs **-3 points** (wiping out 3 full questions), and FactGate validates every response deterministically before release.
- Highlight the **zero-LLM deterministic default** (`all-MiniLM-L6-v2` + FAISS + FTS5 + FactGate 2.0 = `0` instruction LLM tokens, `<75 ms` typical response, zero external network traffic).
- Navigate to **Assistant** (`/assistant`).

### Minute 0:45 – 2:00 | Conversational Shopping + Progressive Verified Streaming + Context Topic Switch (`/assistant`)
1. Ask: **`Backpacks under 2000`**
   - Show progressive verified reveal (with **Normal / Fast / Instant**, **Show complete response**, and **Copy** controls) + staggered grounded product cards (`SKU-*`, authoritative INR prices).
2. Follow up immediately in the same conversation: **`Is shipping free for an order worth ₹499?`**
   - Demonstrate **Context Intelligence + Topic Switch**: RealityCheck does *not* bleed backpacks from Turn 1 into Turn 2; it routes straight to **Policy 2.1**, gives exact threshold facts, and attaches clickable `Policy 2.1` citation popovers.
   - Click the **`Policy 2.1`** citation pill to inspect exact verified evidence (`Facts: Verified`, `Relevance: Verified`) in the **Evidence Inspector**.

### Minute 2:00 – 3:00 | Hinglish + SKU-Boundary PriceGuard + Honest Refusals (`/assistant`)
1. Ask a Hinglish multi-constraint query or follow-up: **`Inme se sabse sasta kaunsa hai?`** or **`place COD order right now`**
   - Show bilingual Hinglish handling and clear refusal (`refuse`) explaining RealityCheck provides grounded product/policy facts but **cannot execute transactions or place orders**.
2. Mention or test a currency-substring SKU (e.g., **`Price of SKU-20RS7G87`**) — **SKU-20RS7G87** and its catalogue `price_inr` remain exact (`0 / 5,000` SKUs corrupted).
3. Ask an out-of-catalogue or ambiguous query (`wireless hair dryer under 500` or bare ambiguous word) to demonstrate **scoped honesty**: empty clarifications clearly surface **Insufficient Evidence / Unverified**, never a fake green Verified badge.

### Minute 3:00 – 4:00 | Live Verification Proof in FactGate Lab (`/verification`)
- Open **FactGate Lab** (`/verification`).
- Run a tampered scenario (e.g., **`Price Hallucination Injection`** or **`Off-topic Policy Answer`**):
  - Watch the 3-step trace (**1. Authoritative Lookup → 2. Claim Verification → 3. Release Verdict**) detect the bad price or off-topic answer and **Repair** or **Block** it deterministically.

### Minute 4:00 – 5:00 | Honest Metrics & Architecture Summary (`/evaluation` & `/system`)
- Open **EvalLab** (`/evaluation`): show official dev score (`1.0000`, `0` hallucinated prices, baseline `0.7315 -> 1.0000`) alongside regression metrics (`frozen_heldout`, `open_world_300`, `audit_50_unseen`) and **Inspect JSON** transparency.
- Close on `/system`: `5,000` products, `38` policy rows (`30` subsections), matching `12/12` official SHA-256 checksums, offline MiniLM + FAISS worker healthy.
