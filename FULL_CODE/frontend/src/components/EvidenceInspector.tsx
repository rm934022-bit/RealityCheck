import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown, FileText, Package, ShieldAlert, X } from "lucide-react";
import { ApiError, api } from "@/api/client";
import type { SubmissionRecord, TurnDiagnostics, VerificationDiagnostics } from "@/api/types";
import { FactGateBadge } from "@/components/FactGateBadge";
import { validateResponseEvidenceSync } from "@/lib/evidenceSync";
import { MOTION_DURATIONS, MOTION_EASE } from "@/lib/motion";
import { formatAttributeLabel, formatAttributeValue, formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

export interface InspectedMessage {
  conversationId: string;
  activeConversationId?: string | null;
  turn: number;
  messageId: string;
  questionId: string;
  responseId: string;
  userQuery: string;
  response: SubmissionRecord;
  recommendedProductIds?: string[];
  supportingProductIds?: string[];
  diagnostics?: TurnDiagnostics;
  verification?: VerificationDiagnostics | null;
}

interface Props {
  selected: InspectedMessage | null;
  initialCitation?: { kind: "product" | "policy"; id: string } | null;
  onClose?: () => void;
}

export function EvidenceInspector({ selected, initialCitation, onClose }: Props) {
  const { catalogueMode } = useUIStore();
  const [activeCit, setActiveCit] = useState<{ kind: "product" | "policy"; id: string } | null>(null);

  const selectionIdentity = selected
    ? `${selected.conversationId}:${selected.messageId}:${selected.responseId}`
    : "";

  const recommendedIds = useMemo(() => {
    if (!selected) return [] as string[];
    return selected.recommendedProductIds ?? [];
  }, [selected]);

  const supportingIds = useMemo(() => {
    if (!selected) return [] as string[];
    if (selected.supportingProductIds && selected.supportingProductIds.length > 0) {
      return selected.supportingProductIds;
    }
    const recSet = new Set(recommendedIds);
    return selected.response.cited_product_ids.filter((pid) => !recSet.has(pid));
  }, [selected, recommendedIds]);

  useEffect(() => {
    if (!selected) {
      setActiveCit(null);
      return;
    }
    if (initialCitation) {
      const validProd =
        initialCitation.kind === "product" && selected.response.cited_product_ids.includes(initialCitation.id);
      const validPol =
        initialCitation.kind === "policy" && selected.response.cited_policy_sections.includes(initialCitation.id);
      if (validProd || validPol) {
        setActiveCit(initialCitation);
        return;
      }
    }
    if (recommendedIds.length > 0) {
      setActiveCit({ kind: "product", id: recommendedIds[0] });
    } else if (supportingIds.length > 0) {
      setActiveCit({ kind: "product", id: supportingIds[0] });
    } else if (selected.response.cited_policy_sections.length > 0) {
      setActiveCit({ kind: "policy", id: selected.response.cited_policy_sections[0] });
    } else {
      setActiveCit(null);
    }
  }, [selectionIdentity, initialCitation]);

  const prodQ = useQuery({
    queryKey: ["evidence-product", catalogueMode, selectionIdentity, activeCit?.kind === "product" ? activeCit.id : ""],
    queryFn: ({ signal }) => api.getProduct(activeCit!.id, signal),
    enabled: Boolean(selected) && activeCit?.kind === "product" && Boolean(activeCit.id),
    retry: false,
  });

  const polQ = useQuery({
    queryKey: ["evidence-policy", catalogueMode, selectionIdentity, activeCit?.kind === "policy" ? activeCit.id : ""],
    queryFn: ({ signal }) => api.getPolicySection(activeCit!.id, signal),
    enabled: Boolean(selected) && activeCit?.kind === "policy" && Boolean(activeCit.id),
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
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg p-1.5 hover:bg-[var(--bg-card)]"
                aria-label="Close evidence inspector"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <p className="rc-supporting-text">
            Click <strong>View Evidence</strong> or any product/policy citation on an assistant reply to verify its
            exact catalogue record and FactGate audit.
          </p>
        </div>
      </div>
    );
  }

  const { response, diagnostics, verification } = selected;
  const ver = diagnostics?.verification ?? verification ?? null;

  const syncResult = validateResponseEvidenceSync({
    conversationId: selected.conversationId,
    activeConversationId: selected.activeConversationId,
    turn: selected.turn,
    messageId: selected.messageId,
    responseId: selected.responseId,
    userQuery: selected.userQuery,
    response,
    recommendedProductIds: recommendedIds,
    supportingProductIds: supportingIds,
    verification: ver,
    activeCitation: activeCit ?? initialCitation,
  });

  const isConversationalTurn =
    syncResult.ok &&
    (ver?.verification_scope === "conversational" || ver?.release_status === "NOT_APPLICABLE") &&
    response.cited_product_ids.length === 0 &&
    response.cited_policy_sections.length === 0;

  const actionTitle = isConversationalTurn
    ? response.action === "refuse"
      ? "Outside shopping scope"
      : "Conversational reply"
    : response.action === "answer"
      ? "Grounded answer"
      : response.action === "clarify"
        ? "Clarification requested"
        : "Unsupported or blocked request";

  return (
    <div className="flex h-full flex-col overflow-y-auto p-5 space-y-5 text-xs">
      {/* Header bound strictly to turn & query */}
      <div className="flex items-start justify-between gap-2 border-b border-[var(--border)] pb-4">
        <div className="min-w-0 space-y-1.5">
          <div className="flex items-center gap-2">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">Evidence Inspector</h2>
            <span className="rounded bg-[var(--bg-card)] px-1.5 py-0.5 font-mono-code text-[11px] text-[var(--text-secondary)]">
              Turn {selected.turn}
            </span>
          </div>
          <p className="truncate text-xs text-[var(--text-secondary)]" title={selected.userQuery}>
            “{selected.userQuery}”
          </p>
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <FactGateBadge
              verification={ver}
              status={ver ? ver.release_status : "UNAVAILABLE"}
              syncResult={syncResult}
              compact={false}
            />
          </div>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-card)] hover:text-[var(--text-primary)]"
            aria-label="Close evidence inspector"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Explicit Mismatch Guard Alert */}
      {!syncResult.ok && (
        <div
          role="alert"
          className="rounded-xl border border-[var(--danger)]/40 bg-[var(--danger-bg)] p-3.5 text-xs text-[var(--danger)] space-y-1"
        >
          <div className="flex items-center gap-1.5 font-semibold">
            <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
            Response and evidence disagree
          </div>
          <ul className="list-disc pl-4 space-y-0.5">
            {syncResult.mismatchReasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      {/* 1. Verification Summary */}
      <section className="space-y-2">
        <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          1. Verification Summary
        </h3>
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3.5 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-[var(--text-primary)]">{actionTitle}</span>
            <span className="font-mono-code text-[11px] uppercase text-[var(--text-secondary)]">
              {response.action}
            </span>
          </div>

          {isConversationalTurn ? (
            <p className="text-xs text-[var(--text-secondary)]">
              Conversational interaction — no catalogue or policy facts cited.
            </p>
          ) : ver ? (
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              <span
                className={`rounded-md border px-2 py-0.5 font-medium ${
                  syncResult.ok && ver.facts_verified !== false
                    ? "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]"
                    : "border-[var(--danger)]/30 bg-[var(--danger-bg)] text-[var(--danger)]"
                }`}
              >
                Facts: {syncResult.ok && ver.facts_verified !== false ? "Verified" : "Unverified"}
              </span>
              <span
                className={`rounded-md border px-2 py-0.5 font-medium ${
                  syncResult.ok && ver.relevance_verified !== false
                    ? "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]"
                    : "border-[var(--warning)]/30 bg-[var(--warning-bg)] text-[var(--warning)]"
                }`}
              >
                Relevance: {syncResult.ok && ver.relevance_verified !== false ? "Verified" : "Unverified"}
              </span>
              {ver.policy_verified === false && (
                <span className="rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 font-medium text-[var(--danger)]">
                  Policy check failed
                </span>
              )}
              {ver.comparison_verified === false && (
                <span className="rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 font-medium text-[var(--danger)]">
                  Comparison check failed
                </span>
              )}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">
              Loaded from persisted conversation history ({response.latency_ms} ms).
            </p>
          )}
        </div>
      </section>

      {/* 2. Product and Policy Sources (Recommended vs Supporting vs Policies) */}
      <section className="space-y-2.5">
        <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
          2. Product & Policy Sources
        </h3>
        {response.cited_product_ids.length === 0 && response.cited_policy_sections.length === 0 ? (
          <p className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3 text-[var(--text-secondary)]">
            No product or policy citations attached to this response.
          </p>
        ) : (
          <div className="space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3.5">
            {recommendedIds.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-medium text-[var(--text-secondary)]">
                  Recommended products ({recommendedIds.length})
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {recommendedIds.map((pid) => (
                    <button
                      key={pid}
                      type="button"
                      onClick={() => setActiveCit({ kind: "product", id: pid })}
                      className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-mono-code text-[11px] transition-colors ${
                        activeCit?.kind === "product" && activeCit.id === pid
                          ? "border-[var(--accent)] bg-[var(--accent-subtle)] text-[var(--accent)] font-semibold"
                          : "border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                      }`}
                    >
                      <Package className="h-3 w-3" aria-hidden="true" />
                      {pid}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {supportingIds.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-medium text-[var(--text-secondary)]">
                  Supporting / compared products ({supportingIds.length})
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {supportingIds.map((pid) => (
                    <button
                      key={pid}
                      type="button"
                      onClick={() => setActiveCit({ kind: "product", id: pid })}
                      className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-mono-code text-[11px] transition-colors ${
                        activeCit?.kind === "product" && activeCit.id === pid
                          ? "border-[var(--accent)] bg-[var(--accent-subtle)] text-[var(--accent)] font-semibold"
                          : "border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                      }`}
                    >
                      <Package className="h-3 w-3" aria-hidden="true" />
                      {pid}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {response.cited_policy_sections.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-medium text-[var(--text-secondary)]">
                  Store policy citations ({response.cited_policy_sections.length})
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {response.cited_policy_sections.map((sec) => (
                    <button
                      key={sec}
                      type="button"
                      onClick={() => setActiveCit({ kind: "policy", id: sec })}
                      className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 font-mono-code text-[11px] transition-colors ${
                        activeCit?.kind === "policy" && activeCit.id === sec
                          ? "border-[var(--accent)] bg-[var(--accent-subtle)] text-[var(--accent)] font-semibold"
                          : "border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                      }`}
                    >
                      <FileText className="h-3 w-3" aria-hidden="true" />
                      Policy {sec}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* 3. Authoritative Product or Policy Record */}
      <AnimatePresence mode="wait">
        {activeCit?.kind === "product" && (
          <motion.section
            key={`prod-${selectionIdentity}-${activeCit.id}`}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
            className="space-y-2.5"
          >
            <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              3. Authoritative Product Information
            </h3>
            <div className="space-y-3 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-3.5">
              {prodQ.isLoading ? (
                <p className="text-[var(--text-secondary)]">Fetching authoritative record…</p>
              ) : prodQ.data ? (
                <>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-[var(--accent)]">{prodQ.data.brand}</p>
                    <p className="rc-card-heading text-[var(--text-primary)]">{prodQ.data.title}</p>
                    <div className="flex items-center justify-between pt-0.5">
                      <span className="font-mono-code text-[11px] text-[var(--text-secondary)]">
                        {prodQ.data.product_id}
                      </span>
                      <Link
                        to={`/product/${encodeURIComponent(prodQ.data.product_id)}`}
                        className="text-xs font-medium text-[var(--accent)] hover:underline"
                      >
                        Product details →
                      </Link>
                    </div>
                  </div>

                  <dl className="grid grid-cols-2 gap-2 border-t border-[var(--border)] pt-2.5 text-xs tabular-nums">
                    <div>
                      <dt className="text-[var(--text-secondary)]">Price</dt>
                      <dd className="font-semibold text-[var(--text-primary)]">{formatInr(prodQ.data.price_inr)}</dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">MRP</dt>
                      <dd className="text-[var(--text-primary)]">{formatInr(prodQ.data.mrp_inr)}</dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Availability</dt>
                      <dd className="font-medium text-[var(--text-primary)]">
                        {formatStockLabel(prodQ.data.stock_status)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Customer rating</dt>
                      <dd className="text-[var(--text-primary)]">
                        {prodQ.data.rating !== null
                          ? `${prodQ.data.rating.toFixed(1)} (${prodQ.data.review_count})`
                          : "Not specified"}
                      </dd>
                    </div>
                  </dl>

                  <div className="border-t border-[var(--border)] pt-2.5 space-y-1.5">
                    <p className="text-xs font-medium text-[var(--text-secondary)]">Specifications</p>
                    <dl className="space-y-1">
                      {Object.entries(prodQ.data.attributes).map(([k, v]) => (
                        <div key={k} className="flex justify-between gap-3 text-xs">
                          <dt className="text-[var(--text-secondary)]">{formatAttributeLabel(k)}</dt>
                          <dd className="text-right font-medium text-[var(--text-primary)]">
                            {formatAttributeValue(v, k)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                </>
              ) : prodQ.error instanceof ApiError && prodQ.error.code === "PRODUCT_ARCHIVED" ? (
                <div className="space-y-1 text-xs">
                  <p className="font-semibold text-[var(--warning)]">Product no longer available (removed from sandbox)</p>
                  <p className="text-[var(--text-secondary)]">
                    {String(prodQ.error.details?.previous_title ?? activeCit.id)} was archived at sandbox revision{" "}
                    {String(prodQ.error.details?.deleted_revision ?? "—")}. Historical reference preserved; excluded from new recommendations.
                  </p>
                </div>
              ) : (
                <p className="text-[var(--danger)]">Failed to load authoritative product record.</p>
              )}
            </div>
          </motion.section>
        )}

        {activeCit?.kind === "policy" && (
          <motion.section
            key={`pol-${selectionIdentity}-${activeCit.id}`}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
            className="space-y-2.5"
          >
            <h3 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              3. Authoritative Store Policy
            </h3>
            <div className="space-y-2 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-3.5">
              <div className="flex items-center justify-between">
                <span className="font-mono-code font-semibold text-[var(--accent)]">Policy {activeCit.id}</span>
                <Link to={`/policies#sec-${activeCit.id}`} className="text-xs font-medium text-[var(--accent)] hover:underline">
                  Read full section →
                </Link>
              </div>
              {polQ.isLoading ? (
                <p className="text-[var(--text-secondary)]">Fetching exact policy passage…</p>
              ) : polQ.data ? (
                <div className="space-y-1.5">
                  <p className="font-semibold text-[var(--text-primary)]">{polQ.data.title}</p>
                  <p className="whitespace-pre-wrap text-xs leading-relaxed text-[var(--text-secondary)]">
                    {polQ.data.raw_text}
                  </p>
                </div>
              ) : (
                <p className="text-[var(--danger)]">Failed to load policy section.</p>
              )}
            </div>
          </motion.section>
        )}
      </AnimatePresence>

      {/* 4. Expandable Technical Diagnostics (collapsed by default per Phase 4) */}
      <details className="group rounded-xl border border-[var(--border)] bg-[var(--bg-card)]">
        <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]">
          <span>4. Technical Diagnostics & Raw Payload</span>
          <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>

        <div className="space-y-3 border-t border-[var(--border)] p-3.5">
          {ver && (
            <div className="grid grid-cols-2 gap-2 rounded-lg bg-[var(--bg-secondary)] p-2.5 rc-technical-meta">
              <div>
                <span className="text-[var(--text-secondary)]">Checked / Verified</span>
                <p className="font-medium text-[var(--text-primary)]">
                  {ver.claims_checked} / {ver.claims_verified}
                </p>
              </div>
              <div>
                <span className="text-[var(--text-secondary)]">Repaired / Blocked</span>
                <p className="font-medium text-[var(--text-primary)]">
                  {ver.claims_repaired} / {ver.claims_blocked}
                </p>
              </div>
              <div>
                <span className="text-[var(--text-secondary)]">FactGate / Backend</span>
                <p className="font-medium text-[var(--text-primary)]">
                  {ver.verification_latency_ms} / {response.latency_ms} ms
                </p>
              </div>
              <div>
                <span className="text-[var(--text-secondary)]">Tokens</span>
                <p className="font-medium text-[var(--text-primary)]">
                  {response.tokens_in + response.tokens_out} tok
                </p>
              </div>
            </div>
          )}

          <div className="space-y-1 rc-technical-meta text-[var(--text-secondary)] break-all">
            <p>conversation_id: {selected.conversationId}</p>
            <p>message_id: {selected.messageId}</p>
            <p>response_id: {selected.responseId}</p>
            <p>question_id: {selected.questionId}</p>
            {diagnostics?.reason_code && <p>reason_code: {diagnostics.reason_code}</p>}
            {ver?.verification_scope && <p>verification_scope: {ver.verification_scope}</p>}
          </div>

          {(response.stated_prices.length > 0 || response.stated_facts.length > 0) && (
            <div className="space-y-1 rounded-lg bg-[var(--bg-secondary)] p-2.5 rc-technical-meta">
              <p className="font-semibold text-[var(--text-primary)]">Structured Claims</p>
              {response.stated_prices.map((sp) => (
                <div key={`sp-${sp.product_id}`} className="flex justify-between gap-2">
                  <span>{sp.product_id}.price_inr</span>
                  <span className="font-semibold">{formatInr(sp.price_inr)}</span>
                </div>
              ))}
              {response.stated_facts.map((sf, idx) => (
                <div key={`sf-${sf.product_id}-${sf.field}-${idx}`} className="flex justify-between gap-2">
                  <span>
                    {sf.product_id}.{sf.field}
                  </span>
                  <span>{formatAttributeValue(sf.value, sf.field)}</span>
                </div>
              ))}
            </div>
          )}

          <pre className="max-h-56 overflow-auto rounded-lg bg-[var(--bg-secondary)] p-2.5 rc-technical-meta text-[11px] text-[var(--text-secondary)]">
            {JSON.stringify({ response, verification: ver }, null, 2)}
          </pre>
        </div>
      </details>
    </div>
  );
}
