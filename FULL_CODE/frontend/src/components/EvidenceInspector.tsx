import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { FileText, Package, X } from "lucide-react";
import { api } from "@/api/client";
import type { SubmissionRecord, TurnDiagnostics, VerificationDiagnostics } from "@/api/types";
import { FactGateBadge } from "@/components/FactGateBadge";
import { MOTION_DURATIONS, MOTION_EASE } from "@/lib/motion";
import { formatAttributeValue, formatInr, formatStockLabel } from "@/lib/utils";

export interface InspectedMessage {
  response: SubmissionRecord;
  diagnostics?: TurnDiagnostics;
  verification?: VerificationDiagnostics | null;
}

interface Props {
  selected: InspectedMessage | null;
  initialCitation?: { kind: "product" | "policy"; id: string } | null;
  onClose?: () => void;
}

export function EvidenceInspector({ selected, initialCitation, onClose }: Props) {
  const [activeCit, setActiveCit] = useState<{ kind: "product" | "policy"; id: string } | null>(null);

  useEffect(() => {
    if (initialCitation) {
      setActiveCit(initialCitation);
      return;
    }
    if (selected?.response.cited_product_ids.length) {
      setActiveCit({ kind: "product", id: selected.response.cited_product_ids[0] });
    } else if (selected?.response.cited_policy_sections.length) {
      setActiveCit({ kind: "policy", id: selected.response.cited_policy_sections[0] });
    } else {
      setActiveCit(null);
    }
  }, [selected, initialCitation]);

  const prodQ = useQuery({
    queryKey: ["product", activeCit?.kind === "product" ? activeCit.id : ""],
    queryFn: ({ signal }) => api.getProduct(activeCit!.id, signal),
    enabled: activeCit?.kind === "product" && Boolean(activeCit.id),
  });

  const polQ = useQuery({
    queryKey: ["policy-section", activeCit?.kind === "policy" ? activeCit.id : ""],
    queryFn: ({ signal }) => api.getPolicySection(activeCit!.id, signal),
    enabled: activeCit?.kind === "policy" && Boolean(activeCit.id),
  });

  useEffect(() => {
    if (!onClose) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!selected) {
    return (
      <div className="flex h-full flex-col justify-between p-5 text-sm text-[var(--text-secondary)]">
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">Evidence Inspector</h2>
            {onClose && (
              <button type="button" onClick={onClose} className="rounded p-1 hover:bg-[var(--bg-secondary)]" aria-label="Close inspector">
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <p>Select any assistant response or citation pill to inspect authoritative catalogue records, policy passages, and FactGate checks.</p>
        </div>
      </div>
    );
  }

  const { response, diagnostics, verification } = selected;
  const ver = diagnostics?.verification ?? verification ?? null;

  return (
    <div className="flex h-full flex-col overflow-y-auto p-4 space-y-5 text-xs">
      <div className="flex items-start justify-between gap-2 border-b border-[var(--border)] pb-3">
        <div className="space-y-1.5">
          <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">Evidence Inspector</h2>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code text-[11px] uppercase">
              action: {response.action}
            </span>
            <FactGateBadge verification={ver} status={ver ? ver.release_status : "UNAVAILABLE"} compact />
          </div>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
            aria-label="Close evidence inspector"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Verification Diagnostics */}
      {ver ? (
        <section className="space-y-2">
          <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            FactGate Diagnostics
          </h3>
          <div className="grid grid-cols-2 gap-2 rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-2.5 tabular-nums">
            <div>
              <span className="text-[var(--text-muted)]">Checked / Verified</span>
              <p className="font-medium text-[var(--text-primary)]">
                {ver.claims_checked} / {ver.claims_verified}
              </p>
            </div>
            <div>
              <span className="text-[var(--text-muted)]">Repaired / Blocked</span>
              <p className="font-medium text-[var(--text-primary)]">
                {ver.claims_repaired} / {ver.claims_blocked}
              </p>
            </div>
            <div>
              <span className="text-[var(--text-muted)]">Verification Latency</span>
              <p className="font-medium text-[var(--text-primary)]">{ver.verification_latency_ms} ms</p>
            </div>
            <div>
              <span className="text-[var(--text-muted)]">Total / Tokens</span>
              <p className="font-medium text-[var(--text-primary)]">
                {response.latency_ms} ms · {response.tokens_in + response.tokens_out} tok
              </p>
            </div>
          </div>
          {diagnostics?.reason_code && (
            <p className="font-mono-code text-[11px] text-[var(--text-secondary)]">
              Reason: {diagnostics.reason_code}
            </p>
          )}
          <div className="flex flex-wrap gap-1.5 text-[11px]">
            <span className={`rounded border px-2 py-0.5 ${ver.facts_verified !== false ? "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]" : "border-[var(--danger)]/30 bg-[var(--danger-bg)] text-[var(--danger)]"}`}>
              Facts: {ver.facts_verified === false ? "Unverified" : "Verified"}
            </span>
            <span className={`rounded border px-2 py-0.5 ${ver.relevance_verified !== false ? "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]" : "border-[var(--warning)]/30 bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
              Relevance: {ver.relevance_verified === false ? "Unverified" : "Verified"}
            </span>
            {ver.policy_verified === false && (
              <span className="rounded border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 text-[var(--danger)]">
                Policy: Failed
              </span>
            )}
            {ver.comparison_verified === false && (
              <span className="rounded border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 text-[var(--danger)]">
                Comparison: Failed
              </span>
            )}
            {ver.verification_scope && (
              <span className="rounded border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code text-[var(--text-secondary)]">
                scope: {ver.verification_scope}
              </span>
            )}
          </div>
        </section>
      ) : (
        <p className="rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-2.5 text-[var(--text-secondary)]">
          Loaded from persisted conversation history ({response.latency_ms} ms · {response.tokens_in + response.tokens_out} tokens).
        </p>
      )}

      {/* Cited Products & Policy Sections */}
      <section className="space-y-2">
        <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          Source Citations
        </h3>
        {response.cited_product_ids.length === 0 && response.cited_policy_sections.length === 0 ? (
          <p className="text-[var(--text-muted)]">No product or policy citations attached to this response.</p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {response.cited_product_ids.map((pid) => (
              <button
                key={pid}
                type="button"
                onClick={() => setActiveCit({ kind: "product", id: pid })}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono-code text-[11px] ${
                  activeCit?.kind === "product" && activeCit.id === pid
                    ? "border-[var(--accent)] bg-[var(--accent)]/10 text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                }`}
              >
                <Package className="h-3 w-3" aria-hidden="true" />
                {pid}
              </button>
            ))}
            {response.cited_policy_sections.map((sec) => (
              <button
                key={sec}
                type="button"
                onClick={() => setActiveCit({ kind: "policy", id: sec })}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono-code text-[11px] ${
                  activeCit?.kind === "policy" && activeCit.id === sec
                    ? "border-[var(--accent)] bg-[var(--accent)]/10 text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                }`}
              >
                <FileText className="h-3 w-3" aria-hidden="true" />
                Policy {sec}
              </button>
            ))}
          </div>
        )}
      </section>

      {/* Active Citation Authoritative Record (smooth transition between product & policy evidence) */}
      <AnimatePresence mode="wait">
        {activeCit?.kind === "product" && (
          <motion.section
            key={`prod-${activeCit.id}`}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
            className="space-y-2 rounded-lg border border-[var(--accent)]/45 bg-[var(--bg-card)] p-3 ring-1 ring-[var(--accent)]/15"
          >
            <div className="flex items-center justify-between">
              <span className="font-mono-code font-semibold text-[var(--accent)]">{activeCit.id}</span>
              <Link
                to={`/product/${encodeURIComponent(activeCit.id)}`}
                className="text-[11px] text-[var(--accent)] hover:underline"
              >
                Open product page →
              </Link>
            </div>
            {prodQ.isLoading ? (
              <p className="text-[var(--text-muted)]">Fetching authoritative record…</p>
            ) : prodQ.data ? (
              <div className="space-y-2">
                <p className="font-medium text-[var(--text-primary)]">{prodQ.data.title}</p>
                <div className="grid grid-cols-2 gap-1.5 text-[11px] tabular-nums">
                  <div>
                    <span className="text-[var(--text-muted)]">price_inr: </span>
                    <span className="font-semibold">{formatInr(prodQ.data.price_inr)}</span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">mrp_inr: </span>
                    <span>{formatInr(prodQ.data.mrp_inr)}</span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">stock_status: </span>
                    <span>{formatStockLabel(prodQ.data.stock_status)}</span>
                  </div>
                  <div>
                    <span className="text-[var(--text-muted)]">rating: </span>
                    <span>{prodQ.data.rating !== null ? `${prodQ.data.rating} (${prodQ.data.review_count})` : "Not specified"}</span>
                  </div>
                </div>
                <div className="border-t border-[var(--border)] pt-2 space-y-1">
                  <p className="text-[11px] font-semibold text-[var(--text-secondary)]">Authoritative attributes</p>
                  {Object.entries(prodQ.data.attributes).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-2 text-[11px]">
                      <span className="font-mono-code text-[var(--text-muted)]">{k}</span>
                      <span className="text-right text-[var(--text-primary)]">{formatAttributeValue(v)}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-[var(--danger)]">Failed to load product record.</p>
            )}
          </motion.section>
        )}

        {activeCit?.kind === "policy" && (
          <motion.section
            key={`pol-${activeCit.id}`}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
            className="space-y-2 rounded-lg border border-[var(--accent)]/45 bg-[var(--bg-card)] p-3 ring-1 ring-[var(--accent)]/15"
          >
            <div className="flex items-center justify-between">
              <span className="font-mono-code font-semibold text-[var(--accent)]">Policy {activeCit.id}</span>
              <Link to={`/policies#sec-${activeCit.id}`} className="text-[11px] text-[var(--accent)] hover:underline">
                View in Store Policies →
              </Link>
            </div>
            {polQ.isLoading ? (
              <p className="text-[var(--text-muted)]">Fetching exact policy passage…</p>
            ) : polQ.data ? (
              <div className="space-y-1.5">
                <p className="font-semibold text-[var(--text-primary)]">{polQ.data.title}</p>
                <p className="whitespace-pre-wrap leading-relaxed text-[var(--text-secondary)]">{polQ.data.raw_text}</p>
              </div>
            ) : (
              <p className="text-[var(--danger)]">Failed to load policy section.</p>
            )}
          </motion.section>
        )}
      </AnimatePresence>

      {/* Structured Stated Prices & Facts */}
      {(response.stated_prices.length > 0 || response.stated_facts.length > 0) && (
        <section className="space-y-2">
          <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Structured Claims
          </h3>
          <div className="space-y-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] p-2.5">
            {response.stated_prices.map((sp) => (
              <div key={`sp-${sp.product_id}`} className="flex justify-between font-mono-code text-[11px]">
                <span>{sp.product_id}.price_inr</span>
                <span className="font-semibold">{formatInr(sp.price_inr)}</span>
              </div>
            ))}
            {response.stated_facts.map((sf, idx) => (
              <div key={`sf-${sf.product_id}-${sf.field}-${idx}`} className="flex justify-between font-mono-code text-[11px]">
                <span>{sf.product_id}.{sf.field}</span>
                <span>{formatAttributeValue(sf.value)}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
