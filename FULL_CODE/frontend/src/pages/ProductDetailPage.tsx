import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, GitCompare, MessageSquare, Star } from "lucide-react";
import { ApiError, api } from "@/api/client";
import { CategoryIllustration } from "@/components/CategoryIllustration";
import { formatAttributeLabel, formatAttributeValue, formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { compareIds, addCompareId, removeCompareId, catalogueMode } = useUIStore();

  const prodQ = useQuery({
    queryKey: ["product", catalogueMode, id],
    queryFn: ({ signal }) => api.getProduct(id!, signal),
    enabled: Boolean(id),
    retry: false,
  });

  if (prodQ.isLoading) {
    return <div className="mx-auto max-w-5xl px-4 py-14 text-sm text-[var(--text-secondary)]">Loading product…</div>;
  }
  if (prodQ.isError || !prodQ.data) {
    const archivedErr = prodQ.error instanceof ApiError && prodQ.error.code === "PRODUCT_ARCHIVED" ? prodQ.error : null;
    return (
      <div className="mx-auto max-w-5xl px-4 py-14 space-y-3">
        {archivedErr ? (
          <div className="rounded-xl border border-[var(--warning)]/40 bg-[var(--warning-bg)] p-4 text-sm">
            <p className="font-semibold text-[var(--warning)]">Product Removed from Sandbox Catalogue</p>
            <p className="mt-1 text-[var(--text-primary)]">
              {String(archivedErr.details?.previous_title ?? id)} (<span className="font-mono-code">{id}</span>) was removed at sandbox revision{" "}
              {String(archivedErr.details?.deleted_revision ?? "—")} and can no longer be recommended or cited.
            </p>
          </div>
        ) : (
          <p className="text-sm text-[var(--danger)]">Product {id} not found in the active {catalogueMode} catalogue.</p>
        )}
        <Link to="/catalogue" className="text-sm text-[var(--accent)] hover:underline">
          ← Back to Catalogue
        </Link>
      </div>
    );
  }

  const p = prodQ.data;
  const inCompare = compareIds.includes(p.product_id);
  const hasWarranty = "warranty_months" in p.attributes && p.attributes.warranty_months !== null;

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8 space-y-8">
      <Link to="/catalogue" className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Catalogue
      </Link>

      <div className="grid gap-8 md:grid-cols-12">
        <div className="md:col-span-5">
          <CategoryIllustration category={p.category} className="h-64 w-full" />
          <p className="mt-2 text-xs text-[var(--text-muted)]">
            Illustrative category graphic. The official catalogue does not store product photographs.
          </p>
        </div>

        <div className="space-y-4 md:col-span-7">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-semibold text-[var(--accent)]">{p.brand}</span>
            <span className="text-[var(--text-muted)]">·</span>
            <span className="text-[var(--text-secondary)]">{p.category} / {p.sub_category}</span>
            <span className="ml-auto font-mono-code text-[var(--text-muted)]">{p.product_id}</span>
          </div>

          <h1 className="font-display text-2xl font-bold sm:text-3xl">{p.title}</h1>

          <div className="flex flex-wrap items-baseline gap-3">
            <span className="font-display text-3xl font-bold tabular-nums">{formatInr(p.price_inr)}</span>
            {p.mrp_inr > p.price_inr && (
              <>
                <span className="text-base line-through tabular-nums text-[var(--text-muted)]">
                  MRP {formatInr(p.mrp_inr)}
                </span>
                <span className="text-xs font-medium text-[var(--verified)]">
                  Save {formatInr(p.discount_inr)}
                </span>
              </>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4 text-sm">
            <span
              className={`font-medium ${
                p.stock_status === "in_stock"
                  ? "text-[var(--verified)]"
                  : p.stock_status === "low_stock"
                    ? "text-[var(--warning)]"
                    : "text-[var(--danger)]"
              }`}
            >
              {formatStockLabel(p.stock_status)}
            </span>
            {p.rating !== null ? (
              <span className="inline-flex items-center gap-1 text-[var(--text-secondary)] tabular-nums">
                <Star className="h-4 w-4 fill-[var(--accent)] text-[var(--accent)]" aria-hidden="true" />
                {p.rating.toFixed(1)} · {p.review_count} reviews
              </span>
            ) : (
              <span className="text-[var(--text-muted)]">Rating: Not specified (0 reviews)</span>
            )}
          </div>

          <p className="text-sm leading-relaxed text-[var(--text-secondary)]">{p.description}</p>

          <div className="flex flex-wrap gap-2.5 pt-2">
            <button
              type="button"
              onClick={() => navigate(`/assistant?q=${encodeURIComponent(`Tell me about ${p.product_id}`)}`)}
              className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--accent-hover)]"
            >
              <MessageSquare className="h-4 w-4" /> Ask about this product
            </button>
            <button
              type="button"
              onClick={() => (inCompare ? removeCompareId(p.product_id) : addCompareId(p.product_id))}
              className="inline-flex items-center gap-2 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-4 py-2 text-sm font-medium hover:bg-[var(--bg-secondary)]"
            >
              <GitCompare className="h-4 w-4" /> {inCompare ? "Remove from Compare" : "Add to Compare"}
            </button>
          </div>
        </div>
      </div>

      {/* Authoritative Attributes Table */}
      <section className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-6 shadow-[var(--shadow-subtle)] space-y-4">
        <h2 className="rc-section-heading text-[var(--text-primary)]">Specifications & Authoritative Details</h2>
        <div className="divide-y divide-[var(--border)] text-sm">
          {Object.entries(p.attributes).map(([k, v]) => (
            <div key={k} className="flex items-center justify-between gap-4 py-2.5">
              <div className="min-w-0">
                <span className="font-medium text-[var(--text-primary)]">{formatAttributeLabel(k)}</span>
                <span className="ml-2 hidden sm:inline rc-technical-meta text-[var(--text-secondary)]">{k}</span>
              </div>
              <span className="text-right font-medium text-[var(--text-primary)]">
                {formatAttributeValue(v, k)}
              </span>
            </div>
          ))}
          {!hasWarranty && (
            <div className="flex items-center justify-between gap-4 py-2.5">
              <span className="font-medium text-[var(--text-primary)]">Warranty</span>
              <span className="text-right text-xs text-[var(--text-secondary)]">
                Not specified — No brand warranty per{" "}
                <Link to="/policies#sec-3.1" className="text-[var(--accent)] underline">
                  Policy 3.1
                </Link>
              </span>
            </div>
          )}
        </div>
      </section>

      {/* Relevant Policy Links */}
      <section className="rounded-xl border border-[var(--border)] bg-[var(--bg-secondary)] p-5 text-xs text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-3">
        <span>Source: `catalogue.csv` ({p.product_id}) · Read-only SQLite record</span>
        <div className="flex flex-wrap gap-3">
          <Link to="/policies#sec-1.1" className="text-[var(--accent)] hover:underline">Returns (1.1)</Link>
          <Link to="/policies#sec-2.1" className="text-[var(--accent)] hover:underline">Shipping (2.1)</Link>
          <Link to="/policies#sec-3.1" className="text-[var(--accent)] hover:underline">Warranty (3.1)</Link>
        </div>
      </section>
    </div>
  );
}
