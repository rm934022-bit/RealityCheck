import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  FileText,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { formatInr } from "../api/client";
import type { ChatResponse } from "../types/api";

interface EvidencePanelProps {
  response: ChatResponse | null;
  onSelectProduct: (productId: string) => void;
}

export function EvidencePanel({ response, onSelectProduct }: EvidencePanelProps) {
  const [expandedAudit, setExpandedAudit] = useState(true);
  const [expandedProducts, setExpandedProducts] = useState<Record<string, boolean>>({});

  if (!response) {
    return (
      <div className="flex h-full flex-col justify-center p-6 text-center text-xs text-[#71717A] space-y-2">
        <Database className="mx-auto h-6 w-6 text-[#A1A1AA]" strokeWidth={1.4} />
        <p className="font-medium text-[#52525B]">Supporting Evidence Inspector</p>
        <p>
          Submit a query to inspect exact database product IDs, verified INR prices, stock quantities,
          policy citations, and deterministic verification checks.
        </p>
      </div>
    );
  }

  const toggleProduct = (id: string) => {
    setExpandedProducts((prev) => ({ ...prev, [id]: !(prev[id] ?? true) }));
  };

  return (
    <div className="space-y-5 p-4 text-xs">
      {/* Deterministic Verification Status */}
      <div className="rounded-md border border-[#E5E5E0] bg-white">
        <button
          type="button"
          onClick={() => setExpandedAudit((v) => !v)}
          className="flex w-full items-center justify-between px-3.5 py-2.5 text-left"
        >
          <span className="flex items-center gap-2 font-medium text-[#18181B]">
            {response.verification.passed ? (
              <ShieldCheck className="h-4 w-4 text-[#14452F]" />
            ) : (
              <ShieldAlert className="h-4 w-4 text-amber-700" />
            )}
            Verification Audit
          </span>
          {expandedAudit ? (
            <ChevronDown className="h-3.5 w-3.5 text-[#71717A]" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-[#71717A]" />
          )}
        </button>

        {expandedAudit && (
          <div className="border-t border-[#E5E5E0] px-3.5 py-3 space-y-2.5 text-[11px]">
            <div className="flex items-center justify-between text-[#52525B]">
              <span>Path</span>
              <span className="font-mono font-medium text-[#18181B] uppercase">
                {response.response_type.replace("_", " ")}
              </span>
            </div>

            <div className="grid grid-cols-3 gap-1.5 rounded bg-[#FAF9F6] p-2 border border-[#E5E5E0] tabular-nums">
              <div>
                <span className="block text-[10px] text-[#71717A]">Latency</span>
                <span className="font-mono text-[#18181B]">
                  {response.telemetry.latency_ms.toFixed(1)} ms
                </span>
              </div>
              <div>
                <span className="block text-[10px] text-[#71717A]">In Tokens</span>
                <span className="font-mono text-[#18181B]">{response.telemetry.input_tokens}</span>
              </div>
              <div>
                <span className="block text-[10px] text-[#71717A]">Out Tokens</span>
                <span className="font-mono text-[#18181B]">{response.telemetry.output_tokens}</span>
              </div>
            </div>

            <div>
              <span className="text-[#71717A] block mb-1">Fact Sources</span>
              <ul className="space-y-1 text-[#52525B]">
                {response.verification.fact_sources.map((src) => (
                  <li key={src} className="flex items-start gap-1.5">
                    <CheckCircle2 className="h-3 w-3 mt-0.5 shrink-0 text-[#14452F]" />
                    <span>{src}</span>
                  </li>
                ))}
              </ul>
            </div>

            {response.verification.rejected_claims.length > 0 && (
              <div className="rounded border border-amber-200 bg-amber-50 p-2 text-amber-900">
                <span className="font-medium block mb-1">Blocked / Rejected Claims</span>
                <ul className="list-disc pl-4 space-y-0.5">
                  {response.verification.rejected_claims.map((c, idx) => (
                    <li key={idx}>{c}</li>
                  ))}
                </ul>
              </div>
            )}

            {response.verification.corrections_applied.length > 0 && (
              <div className="rounded border border-[#E5E5E0] bg-[#FAF9F6] p-2 text-[#52525B]">
                <span className="font-medium text-[#18181B] block mb-1">Guardrails Applied</span>
                <ul className="list-disc pl-4 space-y-0.5">
                  {response.verification.corrections_applied.map((c, idx) => (
                    <li key={idx}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Verified Product Records */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold uppercase tracking-wider text-[11px] text-[#52525B]">
            Retrieved Products ({response.products.length})
          </h3>
        </div>

        {response.products.length === 0 ? (
          <p className="rounded-md border border-[#E5E5E0] bg-white p-3 text-[#71717A]">
            No verified product records cited for this turn.
          </p>
        ) : (
          response.products.map((p) => {
            const isOpen = expandedProducts[p.product_id] ?? true;
            return (
              <div
                key={p.product_id}
                className="rounded-md border border-[#E5E5E0] bg-white overflow-hidden"
              >
                <div className="flex items-start justify-between gap-2 p-3">
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-[#14452F] font-medium">
                        {p.product_id}
                      </span>
                      <span className="text-[11px] text-[#71717A]">{p.brand}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => onSelectProduct(p.product_id)}
                      className="text-left font-medium text-[#18181B] hover:text-[#14452F] line-clamp-2"
                    >
                      {p.title}
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleProduct(p.product_id)}
                    className="p-1 text-[#71717A] hover:text-[#18181B]"
                    aria-label={`Toggle attributes for ${p.product_id}`}
                  >
                    {isOpen ? (
                      <ChevronDown className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>

                <div className="flex items-center justify-between border-t border-[#F3F1EC] bg-[#FAF9F6] px-3 py-2 tabular-nums">
                  <span className="font-semibold text-[#18181B]">
                    {formatInr(p.verified_price_inr)}
                  </span>
                  <span
                    className={
                      p.in_stock ? "text-[#14452F] font-medium" : "text-[#991B1B] font-medium"
                    }
                  >
                    {p.in_stock ? `In stock (${p.stock_qty})` : "Out of stock"}
                  </span>
                </div>

                {isOpen && (
                  <div className="border-t border-[#E5E5E0] px-3 py-2.5 space-y-1.5 text-[11px]">
                    <div className="grid grid-cols-2 gap-x-2 gap-y-1">
                      <span className="text-[#71717A]">Category</span>
                      <span className="text-[#18181B] text-right">{p.category}</span>
                      {p.color && (
                        <>
                          <span className="text-[#71717A]">Color</span>
                          <span className="text-[#18181B] text-right">{p.color}</span>
                        </>
                      )}
                      {p.material && (
                        <>
                          <span className="text-[#71717A]">Material</span>
                          <span className="text-[#18181B] text-right">{p.material}</span>
                        </>
                      )}
                      {p.rating !== null && (
                        <>
                          <span className="text-[#71717A]">Verified Rating</span>
                          <span className="text-[#18181B] text-right tabular-nums">
                            {p.rating.toFixed(1)} / 5 ({p.rating_count})
                          </span>
                        </>
                      )}
                      {Object.entries(p.verified_attributes).map(([k, v]) => (
                        <div key={k} className="contents">
                          <span className="text-[#71717A] capitalize">
                            {k.replace(/_/g, " ")}
                          </span>
                          <span className="font-mono text-[#18181B] text-right truncate">
                            {String(v)}
                          </span>
                        </div>
                      ))}
                    </div>

                    <div className="pt-1 border-t border-[#F3F1EC] text-[10px] font-mono text-[#71717A]">
                      Source: {p.dataset_source}
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Supporting Policy Sections */}
      <div className="space-y-2.5">
        <h3 className="font-semibold uppercase tracking-wider text-[11px] text-[#52525B] flex items-center gap-1.5">
          <FileText className="h-3.5 w-3.5" />
          Policy Sections ({response.policies.length})
        </h3>
        {response.policies.length === 0 ? (
          <p className="rounded-md border border-[#E5E5E0] bg-white p-3 text-[#71717A]">
            No store policy sections required for this turn.
          </p>
        ) : (
          response.policies.map((pol) => (
            <div
              key={pol.section_id}
              className="rounded-md border border-[#E5E5E0] bg-white p-3 space-y-1.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-medium text-[#14452F]">
                  {pol.section_id}
                </span>
                <span className="text-[10px] text-[#71717A]">
                  {pol.is_demonstration ? "Demonstration Policy" : "Official Policy"}
                </span>
              </div>
              <p className="font-medium text-[#18181B]">{pol.title}</p>
              <p className="text-[11px] leading-relaxed text-[#52525B]">{pol.excerpt}</p>
              <p className="text-[10px] font-mono text-[#71717A]">Source: {pol.source_file}</p>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
