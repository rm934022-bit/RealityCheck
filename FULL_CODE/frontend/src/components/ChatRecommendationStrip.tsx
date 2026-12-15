import { Link } from "react-router-dom";
import { useQueries } from "@tanstack/react-query";
import { motion } from "motion/react";
import { GitCompare } from "lucide-react";
import { api } from "@/api/client";
import { cardStaggerContainer, cardStaggerItem } from "@/lib/motion";
import { formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

interface Props {
  productIds: string[];
  animate: boolean;
  onInspectProduct: (productId: string) => void;
}

export function ChatRecommendationStrip({ productIds, animate, onInspectProduct }: Props) {
  const { compareIds, addCompareId, removeCompareId, showToast } = useUIStore();
  const displayIds = productIds.slice(0, 5);

  const queries = useQueries({
    queries: displayIds.map((pid) => ({
      queryKey: ["product", pid],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.getProduct(pid, signal),
      staleTime: 60_000,
    })),
  });

  const resolved = queries.map((q) => q.data).filter((p): p is NonNullable<typeof p> => Boolean(p));
  if (resolved.length === 0) return null;

  return (
    <motion.div
      variants={cardStaggerContainer}
      initial={animate ? "hidden" : false}
      animate="visible"
      className="mt-3 grid gap-2 sm:grid-cols-2"
      aria-label="Grounded cited product cards"
    >
      {resolved.map((p) => {
        const inCompare = compareIds.includes(p.product_id);
        return (
          <motion.div
            key={p.product_id}
            variants={cardStaggerItem}
            onClick={(e) => {
              e.stopPropagation();
              onInspectProduct(p.product_id);
            }}
            className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--bg-main)] p-3 text-xs transition-all duration-200 hover:-translate-y-0.5 hover:border-[var(--border-strong)] hover:shadow-xs"
          >
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-[var(--accent)]">{p.brand}</span>
                <span className="font-mono-code text-[10px] text-[var(--text-muted)]">{p.product_id}</span>
              </div>
              <Link
                to={`/product/${encodeURIComponent(p.product_id)}`}
                onClick={(e) => e.stopPropagation()}
                className="block font-display text-xs font-semibold text-[var(--text-primary)] hover:text-[var(--accent)] line-clamp-2"
              >
                {p.title}
              </Link>
            </div>

            <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2">
              <div className="flex items-baseline gap-1.5 tabular-nums">
                <span className="font-display text-sm font-bold text-[var(--text-primary)]">
                  {formatInr(p.price_inr)}
                </span>
                <span className="text-[10px] text-[var(--text-secondary)]">
                  {formatStockLabel(p.stock_status)}
                </span>
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  if (inCompare) {
                    removeCompareId(p.product_id);
                    showToast(`Removed ${p.product_id} from Compare`, "info");
                  } else {
                    addCompareId(p.product_id);
                    showToast(`Added ${p.product_id} to Compare`, "success");
                  }
                }}
                className={`rc-pressable inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                  inCompare
                    ? "border-[var(--accent)] bg-[var(--accent)]/12 text-[var(--accent)]"
                    : "border-[var(--border)] text-[var(--text-secondary)] hover:border-[var(--border-strong)]"
                }`}
                aria-pressed={inCompare}
              >
                <GitCompare className="h-3 w-3" aria-hidden="true" />
                {inCompare ? "Added" : "Compare"}
              </button>
            </div>
          </motion.div>
        );
      })}
    </motion.div>
  );
}
