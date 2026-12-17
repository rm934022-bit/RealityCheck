import { Link } from "react-router-dom";
import { useQueries } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Archive, ExternalLink, GitCompare, Package, Star } from "lucide-react";
import { ApiError, api } from "@/api/client";
import { CategoryIllustration } from "@/components/CategoryIllustration";
import { cardStaggerContainer, cardStaggerItem } from "@/lib/motion";
import { formatAttributeLabel, formatAttributeValue, formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

interface Props {
  productIds: string[];
  animate: boolean;
  onInspectProduct: (productId: string) => void;
  columns?: 2 | 3;
}

const HIGHLIGHT_ATTR_KEYS = [
  "colour",
  "material",
  "battery_life_hours",
  "bluetooth_version",
  "warranty_months",
  "capacity_ml",
  "capacity_l",
  "fits_laptop_upto_in",
  "water_resistance",
  "wattage_w",
];

export function ChatRecommendationStrip({ productIds, animate, onInspectProduct, columns = 2 }: Props) {
  const { compareIds, addCompareId, removeCompareId, showToast, catalogueMode } = useUIStore();
  const displayIds = productIds.slice(0, 6);

  const queries = useQueries({
    queries: displayIds.map((pid) => ({
      queryKey: ["product", catalogueMode, pid],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.getProduct(pid, signal),
      staleTime: 30_000,
      retry: false,
    })),
  });

  const resolved = queries.map((q) => q.data).filter((p): p is NonNullable<typeof p> => Boolean(p));
  const archivedEntries = queries
    .map((q, idx) => ({ pid: displayIds[idx], err: q.error }))
    .filter((x) => x.err instanceof ApiError && x.err.code === "PRODUCT_ARCHIVED")
    .map((x) => {
      const ae = x.err as ApiError;
      return {
        product_id: x.pid,
        previous_title: String(ae.details?.previous_title ?? x.pid),
        deleted_revision: ae.details?.deleted_revision,
      };
    });
  if (resolved.length === 0 && archivedEntries.length === 0) return null;

  const gridCols =
    columns === 3 && resolved.length >= 3
      ? "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3"
      : "grid-cols-1 sm:grid-cols-2";

  return (
    <motion.div
      variants={cardStaggerContainer}
      initial={animate ? "hidden" : false}
      animate="visible"
      className={`mt-4 grid gap-3 ${gridCols}`}
      aria-label="Grounded cited product cards"
    >
      {resolved.map((p) => {
        const inCompare = compareIds.includes(p.product_id);
        const topSpecs = Object.entries(p.attributes)
          .filter(([, v]) => v !== null && v !== undefined && v !== "")
          .sort((a, b) => {
            const ia = HIGHLIGHT_ATTR_KEYS.indexOf(a[0]);
            const ib = HIGHLIGHT_ATTR_KEYS.indexOf(b[0]);
            return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
          })
          .slice(0, 3);

        const stockClass =
          p.stock_status === "in_stock"
            ? "text-[var(--verified)]"
            : p.stock_status === "low_stock"
              ? "text-[var(--warning)]"
              : "text-[var(--danger)]";

        return (
          <motion.article
            key={p.product_id}
            variants={cardStaggerItem}
            className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-[var(--shadow-subtle)] transition-all duration-150 hover:border-[var(--border-strong)]"
          >
            <div className="space-y-3">
              <div className="flex items-start gap-3">
                <CategoryIllustration
                  category={p.category}
                  className="h-11 w-11 shrink-0 rounded-lg"
                  compact
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[var(--accent)] truncate">{p.brand}</span>
                    <span className={`text-xs font-medium shrink-0 ${stockClass}`}>
                      {formatStockLabel(p.stock_status)}
                    </span>
                  </div>
                  <Link
                    to={`/product/${encodeURIComponent(p.product_id)}`}
                    className="mt-0.5 block rc-card-heading text-[var(--text-primary)] hover:text-[var(--accent)] line-clamp-2"
                  >
                    {p.title}
                  </Link>
                </div>
              </div>

              {/* Price + Rating */}
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div className="flex items-baseline gap-2 tabular-nums">
                  <span className="font-display text-lg font-bold text-[var(--text-primary)]">
                    {formatInr(p.price_inr)}
                  </span>
                  {p.mrp_inr > p.price_inr && (
                    <span className="text-xs line-through text-[var(--text-secondary)]">
                      {formatInr(p.mrp_inr)}
                    </span>
                  )}
                </div>
                {p.rating !== null && (
                  <span className="inline-flex items-center gap-1 text-xs text-[var(--text-secondary)] tabular-nums">
                    <Star className="h-3.5 w-3.5 fill-[var(--accent)] text-[var(--accent)]" aria-hidden="true" />
                    {p.rating.toFixed(1)} ({p.review_count})
                  </span>
                )}
              </div>

              {/* Authoritative Specs */}
              {topSpecs.length > 0 && (
                <dl className="grid grid-cols-2 gap-x-3 gap-y-1 border-t border-[var(--border)] pt-2.5 text-xs">
                  {topSpecs.map(([k, v]) => (
                    <div key={k} className="truncate">
                      <dt className="inline text-[var(--text-secondary)]">{formatAttributeLabel(k)}: </dt>
                      <dd className="inline font-medium text-[var(--text-primary)]">
                        {formatAttributeValue(v, k)}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </div>

            {/* Actions + Citation */}
            <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3 text-xs">
              <div className="flex items-center gap-1.5">
                <Link
                  to={`/product/${encodeURIComponent(p.product_id)}`}
                  className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1 font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
                >
                  View
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    if (inCompare) {
                      removeCompareId(p.product_id);
                      showToast(`Removed ${p.product_id} from Compare`, "info");
                    } else {
                      addCompareId(p.product_id);
                      showToast(`Added ${p.product_id} to Compare`, "success");
                    }
                  }}
                  className={`rc-pressable inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-medium transition-colors ${
                    inCompare
                      ? "border-[var(--accent)] bg-[var(--accent-subtle)] text-[var(--accent)]"
                      : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
                  }`}
                  aria-pressed={inCompare}
                >
                  <GitCompare className="h-3 w-3" aria-hidden="true" />
                  {inCompare ? "Added" : "Compare"}
                </button>
              </div>

              <button
                type="button"
                onClick={() => onInspectProduct(p.product_id)}
                className="rc-pressable inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)]"
                title={`Inspect evidence for ${p.product_id}`}
              >
                <Package className="h-3 w-3" aria-hidden="true" />
                {p.product_id}
              </button>
            </div>
          </motion.article>
        );
      })}
      {archivedEntries.map((arch) => (
        <motion.article
          key={arch.product_id}
          variants={cardStaggerItem}
          className="flex flex-col justify-between rounded-xl border border-[var(--warning)]/35 bg-[var(--warning-bg)] p-4 text-xs"
        >
          <div className="flex items-start gap-2.5">
            <Archive className="mt-0.5 h-4 w-4 shrink-0 text-[var(--warning)]" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-medium text-[var(--text-primary)]">{arch.previous_title}</p>
              <p className="font-mono-code text-[11px] text-[var(--text-secondary)]">{arch.product_id}</p>
              <p className="text-[var(--warning)]">
                Removed / no longer available (sandbox revision {String(arch.deleted_revision ?? "—")})
              </p>
            </div>
          </div>
        </motion.article>
      ))}
    </motion.div>
  );
}
