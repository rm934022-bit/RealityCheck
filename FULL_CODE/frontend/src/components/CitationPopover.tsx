import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { FileText, Package } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import type { PolicySection, ProductOut } from "@/api/types";
import { dropdownReveal } from "@/lib/motion";
import { formatInr, formatStockLabel } from "@/lib/utils";

interface CitationPillProps {
  kind: "product" | "policy";
  id: string;
  active?: boolean;
  onInspect: () => void;
}

export function CitationPill({ kind, id, active = false, onInspect }: CitationPillProps) {
  const [hovered, setHovered] = useState(false);
  const qc = useQueryClient();

  const cachedProd = kind === "product" ? qc.getQueryData<ProductOut>(["product", id]) : undefined;
  const cachedPol = kind === "policy" ? qc.getQueryData<PolicySection>(["policy-section", id]) : undefined;

  return (
    <div
      className="relative inline-block"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        onFocus={() => setHovered(true)}
        onBlur={() => setHovered(false)}
        onClick={(e) => {
          e.stopPropagation();
          onInspect();
        }}
        className={`rc-pressable inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono-code text-[11px] transition-colors ${
          active
            ? "border-[var(--accent)] bg-[var(--accent)]/12 text-[var(--accent)] font-semibold"
            : kind === "product"
              ? "border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--accent)] hover:border-[var(--accent)]"
              : "border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--text-primary)] hover:border-[var(--accent)]"
        }`}
      >
        {kind === "product" ? (
          <Package className="h-3 w-3" aria-hidden="true" />
        ) : (
          <FileText className="h-3 w-3" aria-hidden="true" />
        )}
        {kind === "policy" ? `Policy ${id}` : id}
      </button>

      <AnimatePresence>
        {hovered && (
          <motion.div
            variants={dropdownReveal}
            initial="hidden"
            animate="visible"
            exit="exit"
            role="tooltip"
            className="pointer-events-none absolute bottom-full left-0 z-30 mb-1.5 w-60 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] p-2.5 text-[11px] shadow-md"
          >
            {kind === "product" ? (
              cachedProd ? (
                <div className="space-y-0.5">
                  <p className="font-semibold text-[var(--text-primary)] line-clamp-2">{cachedProd.title}</p>
                  <p className="font-mono-code text-[var(--accent)]">
                    {formatInr(cachedProd.price_inr)} · {formatStockLabel(cachedProd.stock_status)}
                  </p>
                </div>
              ) : (
                <p className="text-[var(--text-secondary)]">Click to inspect authoritative record for {id}</p>
              )
            ) : cachedPol ? (
              <div className="space-y-0.5">
                <p className="font-semibold text-[var(--text-primary)]">
                  Section {cachedPol.section_id}: {cachedPol.title}
                </p>
                <p className="text-[var(--text-secondary)] line-clamp-2">{cachedPol.raw_text}</p>
              </div>
            ) : (
              <p className="text-[var(--text-secondary)]">Click to inspect Section {id} in policy.md</p>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
