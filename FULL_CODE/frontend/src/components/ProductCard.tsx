import { Link, useNavigate } from "react-router-dom";
import { GitCompare, MessageSquare, ShieldCheck, Star } from "lucide-react";
import type { ProductOut } from "@/api/types";
import { CategoryIllustration } from "@/components/CategoryIllustration";
import { formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

interface Props {
  product: ProductOut;
  layout?: "grid" | "list";
  onInspectEvidence?: (productId: string) => void;
}

export function ProductCard({ product, layout = "grid", onInspectEvidence }: Props) {
  const navigate = useNavigate();
  const { compareIds, addCompareId, removeCompareId, showToast } = useUIStore();
  const inCompare = compareIds.includes(product.product_id);

  const stockColor =
    product.stock_status === "in_stock"
      ? "text-[var(--verified)]"
      : product.stock_status === "low_stock"
        ? "text-[var(--warning)]"
        : "text-[var(--danger)]";

  const handleToggleCompare = () => {
    if (inCompare) {
      removeCompareId(product.product_id);
      showToast(`Removed ${product.product_id} from compare`, "info");
    } else if (compareIds.length >= 4) {
      showToast("Compare limit reached (max 4 SKUs)", "warning");
    } else {
      addCompareId(product.product_id);
      showToast(`Added ${product.product_id} to compare`, "success");
    }
  };

  const handleAskAbout = () => {
    navigate(`/assistant?q=${encodeURIComponent(`Tell me the price, stock and specs of ${product.product_id}`)}`);
  };

  return (
    <article
      className={`rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-[var(--shadow-subtle)] transition-all duration-150 hover:border-[var(--border-strong)] ${
        layout === "list" ? "flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between" : "flex flex-col gap-3"
      }`}
    >
      <div className={layout === "list" ? "flex items-center gap-4 min-w-0 flex-1" : "flex flex-col gap-3"}>
        <CategoryIllustration
          category={product.category}
          subCategory={product.sub_category}
          variant={layout === "list" ? "compact" : "card"}
          className={layout === "list" ? "h-20 w-28 shrink-0 rounded-lg" : "h-32 w-full rounded-lg"}
        />
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
            <span className="font-medium text-[var(--accent)]">{product.brand}</span>
            <span className="rc-technical-meta text-[var(--text-secondary)]">{product.product_id}</span>
          </div>
          <Link
            to={`/product/${encodeURIComponent(product.product_id)}`}
            className="block rc-card-heading text-[var(--text-primary)] hover:text-[var(--accent)] line-clamp-2"
          >
            {product.title}
          </Link>
          <p className="text-xs text-[var(--text-secondary)]">
            {product.category} · {product.sub_category}
          </p>
        </div>
      </div>

      <div className={layout === "list" ? "flex flex-col items-end gap-2 shrink-0" : "mt-auto space-y-3 pt-1"}>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex items-baseline gap-2">
            <span className="font-display text-lg font-bold tabular-nums text-[var(--text-primary)]">
              {formatInr(product.price_inr)}
            </span>
            {product.mrp_inr > product.price_inr && (
              <span className="text-xs line-through tabular-nums text-[var(--text-muted)]">
                {formatInr(product.mrp_inr)}
              </span>
            )}
          </div>
          <span className={`text-xs font-medium ${stockColor}`}>
            {formatStockLabel(product.stock_status)}
          </span>
        </div>

        <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
          {product.rating !== null ? (
            <span className="inline-flex items-center gap-1 tabular-nums">
              <Star className="h-3.5 w-3.5 fill-[var(--accent)] text-[var(--accent)]" aria-hidden="true" />
              {product.rating.toFixed(1)} ({product.review_count})
            </span>
          ) : (
            <span className="text-[var(--text-muted)]">No reviews yet ({product.review_count})</span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--border)] pt-2.5 text-xs">
          <Link
            to={`/product/${encodeURIComponent(product.product_id)}`}
            className="rounded-md border border-[var(--border)] px-2.5 py-1 font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
          >
            Details
          </Link>
          <button
            type="button"
            onClick={handleToggleCompare}
            className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-medium transition-colors ${
              inCompare
                ? "border-[var(--accent)] bg-[var(--accent)]/10 text-[var(--accent)]"
                : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
            }`}
            aria-pressed={inCompare}
          >
            <GitCompare className="h-3 w-3" aria-hidden="true" />
            {inCompare ? "Added" : "Compare"}
          </button>
          <button
            type="button"
            onClick={handleAskAbout}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2.5 py-1 font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
          >
            <MessageSquare className="h-3 w-3" aria-hidden="true" />
            Ask
          </button>
          {onInspectEvidence && (
            <button
              type="button"
              onClick={() => onInspectEvidence(product.product_id)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2.5 py-1 font-medium text-[var(--verified)] hover:bg-[var(--verified-bg)]"
            >
              <ShieldCheck className="h-3 w-3" aria-hidden="true" />
              Evidence
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
