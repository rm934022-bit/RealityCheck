import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useQueries } from "@tanstack/react-query";
import { Plus, Trash2, X } from "lucide-react";
import { api } from "@/api/client";
import { formatAttributeLabel, formatAttributeValue, formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

export default function ComparePage() {
  const { compareIds, addCompareId, removeCompareId, clearCompareIds, showToast, catalogueMode } = useUIStore();
  const [skuInput, setSkuInput] = useState("");

  const queries = useQueries({
    queries: compareIds.map((pid) => ({
      queryKey: ["product", catalogueMode, pid],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.getProduct(pid, signal),
      retry: false,
    })),
  });

  const products = queries.map((q) => q.data).filter((p): p is NonNullable<typeof p> => Boolean(p));
  const allAttrKeys = Array.from(new Set(products.flatMap((p) => Object.keys(p.attributes)))).sort();
  const minPrice = products.length >= 2 ? Math.min(...products.map((p) => p.price_inr)) : null;

  const handleAdd = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = skuInput.trim().toUpperCase();
    if (!cleaned) return;
    if (compareIds.includes(cleaned)) {
      showToast(`${cleaned} is already in comparison`, "info");
      setSkuInput("");
      return;
    }
    addCompareId(cleaned);
    showToast(`Added ${cleaned} to compare`, "success");
    setSkuInput("");
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-bold">Compare Products</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Side-by-side authoritative comparison (up to 4 SKUs). Missing attributes are shown as Not specified.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <form onSubmit={handleAdd} className="flex items-center gap-2">
            <input
              type="text"
              value={skuInput}
              onChange={(e) => setSkuInput(e.target.value)}
              placeholder="Add SKU (e.g. SKU-JRA5EIMA)"
              aria-label="Add product ID to compare"
              disabled={compareIds.length >= 4}
              className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-sm font-mono-code"
            />
            <button
              type="submit"
              disabled={compareIds.length >= 4 || !skuInput.trim()}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--accent)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </form>
          {compareIds.length > 0 && (
            <button
              type="button"
              onClick={clearCompareIds}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--danger)]"
            >
              <Trash2 className="h-3.5 w-3.5" /> Clear all
            </button>
          )}
        </div>
      </div>

      {compareIds.length === 0 ? (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-10 text-center space-y-3">
          <p className="font-display text-base font-semibold">No products selected for comparison</p>
          <p className="text-sm text-[var(--text-secondary)]">
            Add products from the <Link to="/catalogue" className="text-[var(--accent)] underline">Catalogue</Link> or enter a SKU above.
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--bg-card)] shadow-[var(--shadow-subtle)]">
          <table className="w-full min-w-[640px] border-collapse text-left text-sm">
            <thead className="sticky top-0 z-10 bg-[var(--bg-secondary)]">
              <tr className="border-b border-[var(--border)] bg-[var(--bg-secondary)]">
                <th className="w-44 p-3.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  Specification
                </th>
                {products.map((p) => (
                  <th key={p.product_id} className="p-3.5 align-top">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="rc-technical-meta text-[var(--accent)]">{p.product_id}</span>
                        <Link
                          to={`/product/${encodeURIComponent(p.product_id)}`}
                          className="mt-0.5 block rc-card-heading hover:text-[var(--accent)]"
                        >
                          {p.title}
                        </Link>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          removeCompareId(p.product_id);
                          showToast(`Removed ${p.product_id} from compare`, "info");
                        }}
                        className="rc-pressable rounded p-1 text-[var(--text-secondary)] hover:text-[var(--danger)]"
                        aria-label={`Remove ${p.product_id}`}
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              <tr>
                <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">Brand</td>
                {products.map((p) => <td key={p.product_id} className="p-3.5">{p.brand}</td>)}
              </tr>
              <tr>
                <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">Selling price</td>
                {products.map((p) => (
                  <td key={p.product_id} className="p-3.5 font-semibold tabular-nums">
                    {formatInr(p.price_inr)}{" "}
                    {minPrice !== null && p.price_inr === minPrice && (
                      <span className="ml-1.5 rounded bg-[var(--verified-bg)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--verified)]">
                        Lowest price
                      </span>
                    )}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">MRP</td>
                {products.map((p) => <td key={p.product_id} className="p-3.5 tabular-nums">{formatInr(p.mrp_inr)}</td>)}
              </tr>
              <tr>
                <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">Availability</td>
                {products.map((p) => <td key={p.product_id} className="p-3.5">{formatStockLabel(p.stock_status)}</td>)}
              </tr>
              <tr>
                <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">Customer rating</td>
                {products.map((p) => (
                  <td key={p.product_id} className="p-3.5 tabular-nums">
                    {p.rating !== null ? `${p.rating.toFixed(1)} (${p.review_count})` : "Not specified"}
                  </td>
                ))}
              </tr>
              {allAttrKeys.map((key) => {
                const rowValues = products.map((p) =>
                  key in p.attributes ? formatAttributeValue(p.attributes[key], key) : "Not specified",
                );
                const differs = products.length >= 2 && new Set(rowValues).size > 1;
                return (
                  <tr key={key} className={differs ? "bg-[var(--accent-subtle)]/40" : undefined}>
                    <td className="p-3.5 text-xs font-medium text-[var(--text-secondary)]">
                      <span>{formatAttributeLabel(key)}</span>
                      {differs && (
                        <span className="ml-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--accent)]">
                          Differs
                        </span>
                      )}
                    </td>
                    {products.map((p, idx) => (
                      <td key={p.product_id} className="p-3.5">
                        {rowValues[idx]}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
