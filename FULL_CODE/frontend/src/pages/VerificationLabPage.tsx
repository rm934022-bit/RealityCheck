import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { CheckCircle2, ShieldAlert, ShieldCheck, Wrench } from "lucide-react";
import { api } from "@/api/client";
import type { FactGateVerifyResponse, FinalAction } from "@/api/types";
import { FactGateBadge } from "@/components/FactGateBadge";
import { cardStaggerContainer, cardStaggerItem, MOTION_EASE } from "@/lib/motion";
import { formatInr } from "@/lib/utils";

type ScenarioKey =
  | "wrong_price"
  | "fake_sku"
  | "wrong_stock"
  | "unsupported_attr"
  | "invalid_policy"
  | "off_topic_policy"
  | "wrong_comparison"
  | "budget_violation"
  | "mrp_as_price"
  | "wrong_discount";

const SCENARIO_LABELS: Record<ScenarioKey, string> = {
  wrong_price: "Wrong selling price",
  fake_sku: "Fake product ID",
  wrong_stock: "Wrong stock status",
  unsupported_attr: "Unsupported attribute",
  invalid_policy: "Non-existent policy citation (99.9)",
  off_topic_policy: "Off-topic policy citation (1.1 on shipping)",
  wrong_comparison: "Contradicted comparison direction",
  budget_violation: "Budget violation",
  mrp_as_price: "MRP presented as selling price",
  wrong_discount: "Incorrect discount arithmetic",
};

export default function VerificationLabPage() {
  const [sku, setSku] = useState("SKU-JRA5EIMA");
  const [scenario, setScenario] = useState<ScenarioKey>("wrong_price");
  const [customValue, setCustomValue] = useState("9999");
  const [result, setResult] = useState<FactGateVerifyResponse | null>(null);

  const prodQ = useQuery({
    queryKey: ["product", sku],
    queryFn: ({ signal }) => api.getProduct(sku.trim().toUpperCase(), signal),
    enabled: Boolean(sku.trim()),
  });

  const verifyMut = useMutation({
    mutationFn: (payload: Parameters<typeof api.verifyFactGate>[0]) => api.verifyFactGate(payload),
    onSuccess: (data) => setResult(data),
  });

  const handleRun = (e: FormEvent) => {
    e.preventDefault();
    const p = prodQ.data;
    if (!p) return;
    const targetSku = p.product_id;
    const numVal = Number(customValue) || 9999;

    let action: FinalAction = "answer";
    let answerText = `${targetSku} costs ₹${numVal}.`;
    let citedPids = [targetSku];
    let citedSecs: string[] = [];
    let statedPrices = [{ product_id: targetSku, price_inr: p.price_inr }];
    let statedFacts: Array<{ product_id: string; field: string; value: unknown }> = [];
    let convQueries = [`Tell me about ${targetSku}`];
    let hardConstraints: Record<string, unknown> | null = null;

    switch (scenario) {
      case "wrong_price":
        statedPrices = [{ product_id: targetSku, price_inr: numVal }];
        break;
      case "fake_sku":
        citedPids = ["SKU-FAKE9999"];
        answerText = "Fake item SKU-FAKE9999 costs ₹199.";
        statedPrices = [{ product_id: "SKU-FAKE9999", price_inr: 199 }];
        break;
      case "wrong_stock":
        answerText = `${targetSku} stock status check.`;
        statedPrices = [];
        statedFacts = [
          {
            product_id: targetSku,
            field: "stock_status",
            value: p.stock_status === "in_stock" ? "out_of_stock" : "in_stock",
          },
        ];
        break;
      case "unsupported_attr":
        answerText = `${targetSku} is waterproof.`;
        statedPrices = [];
        statedFacts = [{ product_id: targetSku, field: "waterproof", value: true }];
        break;
      case "invalid_policy":
        answerText = "Per Policy 99.9, returns are allowed anytime.";
        citedPids = [];
        citedSecs = ["99.9"];
        statedPrices = [];
        convQueries = ["What is the return window?"];
        break;
      case "off_topic_policy":
        answerText = "Returns take 7 days per Policy 1.1.";
        citedPids = [];
        citedSecs = ["1.1"];
        statedPrices = [];
        convQueries = ["Is shipping free for ₹499?"];
        break;
      case "wrong_comparison":
        answerText = "SKU-PUNR8JFD is cheaper than SKU-JRA5EIMA.";
        citedPids = ["SKU-PUNR8JFD", "SKU-JRA5EIMA"];
        citedSecs = [];
        statedPrices = [
          { product_id: "SKU-PUNR8JFD", price_inr: 679 },
          { product_id: "SKU-JRA5EIMA", price_inr: 549 },
        ];
        convQueries = ["Which is cheaper, SKU-PUNR8JFD or SKU-JRA5EIMA?"];
        break;
      case "budget_violation": {
        const strictBudget = Math.max(10, p.price_inr - 100);
        answerText = `Recommended: ${targetSku} (₹${p.price_inr}).`;
        hardConstraints = { max_price_inr: strictBudget, max_price_inclusive: false };
        convQueries = [`Show products under ₹${strictBudget}`];
        break;
      }
      case "mrp_as_price":
        answerText = `${targetSku} costs ₹${p.mrp_inr}.`;
        statedPrices = [{ product_id: targetSku, price_inr: p.mrp_inr }];
        break;
      case "wrong_discount":
        answerText = `${targetSku} discount is ₹999.`;
        statedPrices = [];
        statedFacts = [{ product_id: targetSku, field: "discount_inr", value: 999 }];
        break;
    }

    verifyMut.mutate({
      question_id: `LAB-${scenario.toUpperCase()}`,
      action,
      answer_text: answerText,
      cited_product_ids: citedPids,
      cited_policy_sections: citedSecs,
      stated_prices: statedPrices,
      stated_facts: statedFacts,
      conversation_queries: convQueries,
      hard_constraints: hardConstraints,
    });
  };

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8 space-y-8">
      <div className="space-y-2 border-b border-[var(--border)] pb-6">
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warning)]">
          <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
          Live Verification Demonstration
        </span>
        <h1 className="rc-page-heading text-[var(--text-primary)]">FactGate Lab</h1>
        <p className="rc-supporting-text max-w-2xl text-[var(--text-secondary)]">
          Proposed claim → Authoritative evidence → Verification outcome. Test how{" "}
          <span className="rc-technical-meta">POST /api/v1/verification/verify</span> catches, repairs, or blocks
          errors deterministically before any response reaches shoppers.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Controls & Authoritative Record */}
        <div className="min-w-0 space-y-5 lg:col-span-5">
          <form onSubmit={handleRun} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-4">
            <h2 className="rc-card-heading text-[var(--text-primary)]">1. Proposed Claim</h2>
            <div className="space-y-1.5">
              <label htmlFor="lab-sku" className="text-xs font-medium text-[var(--text-secondary)]">
                Target Official SKU
              </label>
              <input
                id="lab-sku"
                type="text"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm font-mono-code"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="lab-scenario" className="text-xs font-medium text-[var(--text-secondary)]">
                Error Injection Scenario
              </label>
              <select
                id="lab-scenario"
                value={scenario}
                onChange={(e) => setScenario(e.target.value as ScenarioKey)}
                className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm"
              >
                {Object.entries(SCENARIO_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>

            {scenario === "wrong_price" && (
              <div className="space-y-1.5">
                <label htmlFor="lab-price" className="text-xs font-medium text-[var(--text-secondary)]">
                  Injected Wrong Selling Price (₹)
                </label>
                <input
                  id="lab-price"
                  type="number"
                  value={customValue}
                  onChange={(e) => setCustomValue(e.target.value)}
                  className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm font-mono-code"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={verifyMut.isPending || !prodQ.data}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
            >
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              {verifyMut.isPending ? "Running FactGate…" : "Run FactGate Verification"}
            </button>
            {prodQ.isError && (
              <p className="text-xs text-[var(--danger)]">
                Unable to load authoritative SKU record from backend. Check connection or SKU ID.
              </p>
            )}
          </form>

          {prodQ.data && (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-secondary)] p-5 space-y-2 text-xs">
              <h3 className="rc-card-heading text-[var(--text-primary)]">2. Authoritative Evidence</h3>
              <p className="font-medium text-[var(--text-primary)]">{prodQ.data.title}</p>
              <div className="grid grid-cols-2 gap-2 tabular-nums">
                <div>Selling price: <span className="font-semibold">{formatInr(prodQ.data.price_inr)}</span></div>
                <div>MRP: <span className="font-semibold">{formatInr(prodQ.data.mrp_inr)}</span></div>
                <div>Availability: <span className="font-semibold">{prodQ.data.stock_status}</span></div>
                <div>Discount: <span className="font-semibold">{formatInr(prodQ.data.discount_inr)}</span></div>
              </div>
            </div>
          )}
        </div>

        {/* Live FactGate Output */}
        <div className="min-w-0 lg:col-span-7">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-6 shadow-[var(--shadow-subtle)] space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
              <h2 className="rc-card-heading text-[var(--text-primary)]">3. Verification Outcome</h2>
              {result && <FactGateBadge verification={result.diagnostics} status={result.diagnostics.release_status} />}
            </div>

            {!result ? (
              <p className="py-12 text-center text-sm text-[var(--text-secondary)]">
                Select a scenario and run FactGate to inspect live backend claim-level verification.
              </p>
            ) : (
              <AnimatePresence mode="wait">
                <motion.div
                  key={`${scenario}-${result.diagnostics.verification_latency_ms}-${result.diagnostics.release_status}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.2, ease: MOTION_EASE }}
                  className="space-y-4 text-xs"
                >
                  {/* Step-by-step trace driven exclusively by real backend diagnostics */}
                  <motion.ol
                    variants={cardStaggerContainer}
                    initial="hidden"
                    animate="visible"
                    className="grid gap-2 sm:grid-cols-3"
                    aria-label="FactGate verification trace"
                  >
                    <motion.li
                      variants={cardStaggerItem}
                      className="rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-2.5 space-y-0.5"
                    >
                      <span className="font-mono-code text-[10px] uppercase text-[var(--text-muted)]">
                        1. Authoritative Lookup
                      </span>
                      <p className="font-semibold text-[var(--text-primary)]">
                        {prodQ.data ? `${prodQ.data.product_id} (${formatInr(prodQ.data.price_inr)})` : sku}
                      </p>
                    </motion.li>
                    <motion.li
                      variants={cardStaggerItem}
                      className="rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-2.5 space-y-0.5"
                    >
                      <span className="font-mono-code text-[10px] uppercase text-[var(--text-muted)]">
                        2. Claim Verification
                      </span>
                      <p className="font-semibold text-[var(--text-primary)] inline-flex items-center gap-1">
                        {result.diagnostics.release_status === "BLOCKED" ? (
                          <ShieldAlert className="h-3.5 w-3.5 text-[var(--danger)]" />
                        ) : result.diagnostics.release_status === "REPAIRED" ? (
                          <Wrench className="h-3.5 w-3.5 text-[var(--warning)]" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5 text-[var(--verified)]" />
                        )}
                        {result.diagnostics.release_status}
                      </p>
                    </motion.li>
                    <motion.li
                      variants={cardStaggerItem}
                      className="rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-2.5 space-y-0.5"
                    >
                      <span className="font-mono-code text-[10px] uppercase text-[var(--text-muted)]">
                        3. Backend Duration
                      </span>
                      <p className="font-semibold text-[var(--text-primary)] tabular-nums">
                        {result.diagnostics.verification_latency_ms} ms measured
                      </p>
                    </motion.li>
                  </motion.ol>

                  <div className="grid grid-cols-2 gap-3 rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-3 sm:grid-cols-4 tabular-nums">
                    <div>
                      <span className="text-[var(--text-muted)]">Released Action</span>
                      <p className="font-mono-code font-semibold uppercase">{result.record.action}</p>
                    </div>
                    <div>
                      <span className="text-[var(--text-muted)]">Checked / Repaired</span>
                      <p className="font-semibold">
                        {result.diagnostics.claims_checked} / {result.diagnostics.claims_repaired}
                      </p>
                    </div>
                    <div>
                      <span className="text-[var(--text-muted)]">Blocked / Violations</span>
                      <p className="font-semibold">
                        {result.diagnostics.claims_blocked} / {result.diagnostics.constraint_violations_detected}
                      </p>
                    </div>
                    <div>
                      <span className="text-[var(--text-muted)]">Duration</span>
                      <p className="font-semibold">{result.diagnostics.verification_latency_ms} ms</p>
                    </div>
                  </div>

                  <div>
                    <p className="font-semibold text-[var(--text-secondary)]">Safe Released Text</p>
                    <p className="mt-1 rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3 text-sm text-[var(--text-primary)]">
                      {result.record.answer_text}
                    </p>
                  </div>

                  {result.diagnostics.adjustments.length > 0 && (
                    <div>
                      <p className="font-semibold text-[var(--text-secondary)]">Detected Errors & Adjustments</p>
                      <ul className="mt-1 list-disc pl-5 space-y-1 text-[var(--warning)]">
                        {result.diagnostics.adjustments.map((adj, i) => (
                          <li key={i}>{adj}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div>
                    <p className="font-semibold text-[var(--text-secondary)]">Released Structured Payload</p>
                    <pre className="mt-1 max-h-52 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-3 font-mono-code text-[11px]">
                      {JSON.stringify(result.record, null, 2)}
                    </pre>
                  </div>
                </motion.div>
              </AnimatePresence>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
