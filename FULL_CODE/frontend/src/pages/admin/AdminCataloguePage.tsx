import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { api } from "@/api/client";
import type { ProductOut, StockStatus } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { formatInr, formatStockLabel } from "@/lib/utils";
import { useUIStore } from "@/store/useUIStore";

const PAGE_SIZE = 20;

export default function AdminCataloguePage() {
  const qc = useQueryClient();
  const { showToast } = useUIStore();

  const [searchInput, setSearchInput] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [category, setCategory] = useState("");
  const [subCategory, setSubCategory] = useState("");
  const [brand, setBrand] = useState("");
  const [stockStatus, setStockStatus] = useState<StockStatus | "">("");
  const [sortBy, setSortBy] = useState<"product_id" | "price_inr" | "mrp_inr" | "rating" | "review_count" | "title">(
    "product_id",
  );
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  const [deleteTarget, setDeleteTarget] = useState<ProductOut | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQ(searchInput.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const schemaQ = useQuery({
    queryKey: ["admin-schema"],
    queryFn: ({ signal }) => api.admin.getSchema(signal),
  });

  const listQ = useQuery({
    queryKey: ["admin-products", page, debouncedQ, category, subCategory, brand, stockStatus, sortBy, sortDir],
    queryFn: ({ signal }) =>
      api.admin.listProducts(
        {
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
          q: debouncedQ || undefined,
          category: category || undefined,
          sub_category: subCategory || undefined,
          brand: brand || undefined,
          stock_status: stockStatus || undefined,
          sort_by: sortBy,
          sort_dir: sortDir,
        },
        signal,
      ),
  });

  const deleteMut = useMutation({
    mutationFn: (productId: string) => api.admin.deleteProduct(productId),
    onSuccess: (res) => {
      setDeleteTarget(null);
      void qc.invalidateQueries();
      showToast(
        `Removed ${res.deleted_product_id ?? "product"} (rev ${res.sync_status.revision} · sync ${res.sync_status.last_sync_duration_ms} ms)`,
        "success",
      );
    },
    onError: (err) => {
      showToast(err instanceof Error ? err.message : "Failed to remove product", "warning");
    },
  });

  const subCats = category ? (schemaQ.data?.sub_categories_by_category[category] ?? []) : [];
  const items = listQ.data?.items ?? [];
  const total = listQ.data?.pagination.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="rc-page-heading text-[var(--text-primary)]">Sandbox Catalogue Management</h1>
          <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
            {total.toLocaleString("en-IN")} sandbox products matching current filters.
          </p>
        </div>
        <Link
          to="/admin/products/new"
          className="rc-pressable inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 py-2 text-xs font-medium text-white hover:bg-[var(--accent-hover)]"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          New Sandbox Product
        </Link>
      </div>

      {/* Filters Bar */}
      <div className="grid gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 sm:grid-cols-2 lg:grid-cols-6">
        <div className="relative lg:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search SKU, title, or brand…"
            aria-label="Search sandbox products"
            className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] pl-8 pr-3 py-1.5 text-xs text-[var(--text-primary)]"
          />
        </div>

        <select
          aria-label="Filter by category"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setSubCategory("");
            setPage(1);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1.5 text-xs"
        >
          <option value="">All Categories</option>
          {(schemaQ.data?.categories ?? []).map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by subcategory"
          value={subCategory}
          disabled={!category}
          onChange={(e) => {
            setSubCategory(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1.5 text-xs disabled:opacity-50"
        >
          <option value="">All Subcategories</option>
          {subCats.map((sc) => (
            <option key={sc} value={sc}>
              {sc}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by brand"
          value={brand}
          onChange={(e) => {
            setBrand(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1.5 text-xs"
        >
          <option value="">All Brands</option>
          {(schemaQ.data?.brands ?? []).map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>

        <div className="flex gap-2">
          <select
            aria-label="Filter by stock status"
            value={stockStatus}
            onChange={(e) => {
              setStockStatus(e.target.value as StockStatus | "");
              setPage(1);
            }}
            className="flex-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2 py-1.5 text-xs"
          >
            <option value="">All Stock</option>
            <option value="in_stock">In Stock</option>
            <option value="low_stock">Low Stock</option>
            <option value="out_of_stock">Out of Stock</option>
          </select>

          <select
            aria-label="Sort products"
            value={`${sortBy}:${sortDir}`}
            onChange={(e) => {
              const [sb, sd] = e.target.value.split(":") as [typeof sortBy, "asc" | "desc"];
              setSortBy(sb);
              setSortDir(sd);
              setPage(1);
            }}
            className="flex-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2 py-1.5 text-xs"
          >
            <option value="product_id:asc">SKU (A–Z)</option>
            <option value="price_inr:asc">Price ↑</option>
            <option value="price_inr:desc">Price ↓</option>
            <option value="rating:desc">Rating ↓</option>
            <option value="review_count:desc">Reviews ↓</option>
            <option value="title:asc">Title (A–Z)</option>
          </select>
        </div>
      </div>

      {/* Server-Paginated Product Table */}
      <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--bg-card)] shadow-[var(--shadow-subtle)]">
        <table className="w-full min-w-[920px] text-left text-xs">
          <thead className="border-b border-[var(--border)] bg-[var(--bg-secondary)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
            <tr>
              <th className="px-3.5 py-2.5">Product ID</th>
              <th className="px-3.5 py-2.5">Title</th>
              <th className="px-3.5 py-2.5">Brand</th>
              <th className="px-3.5 py-2.5">Category / Subcategory</th>
              <th className="px-3.5 py-2.5 text-right">Price</th>
              <th className="px-3.5 py-2.5 text-right">MRP</th>
              <th className="px-3.5 py-2.5">Stock</th>
              <th className="px-3.5 py-2.5 text-right">Rating (Reviews)</th>
              <th className="px-3.5 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {listQ.isLoading ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-[var(--text-secondary)]">
                  Loading catalogue records…
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-[var(--text-secondary)]">
                  No sandbox products match those filters.
                </td>
              </tr>
            ) : (
              items.map((p) => {
                const stockTone =
                  p.stock_status === "in_stock"
                    ? "bg-[var(--verified-bg)] text-[var(--verified)]"
                    : p.stock_status === "low_stock"
                      ? "bg-[var(--warning-bg)] text-[var(--warning)]"
                      : "bg-[var(--danger-bg)] text-[var(--danger)]";
                return (
                  <tr key={p.product_id} className="hover:bg-[var(--bg-secondary)]/50">
                    <td className="px-3.5 py-2.5 font-mono-code font-semibold text-[var(--accent)]">
                      {p.product_id}
                    </td>
                    <td className="px-3.5 py-2.5 max-w-[260px] font-medium text-[var(--text-primary)] truncate" title={p.title}>
                      {p.title}
                    </td>
                    <td className="px-3.5 py-2.5 text-[var(--text-secondary)]">{p.brand}</td>
                    <td className="px-3.5 py-2.5 text-[var(--text-secondary)]">
                      {p.category} / <span className="text-[var(--text-primary)]">{p.sub_category}</span>
                    </td>
                    <td className="px-3.5 py-2.5 text-right font-semibold tabular-nums">{formatInr(p.price_inr)}</td>
                    <td className="px-3.5 py-2.5 text-right tabular-nums text-[var(--text-muted)]">{formatInr(p.mrp_inr)}</td>
                    <td className="px-3.5 py-2.5">
                      <span className={`rounded px-2 py-0.5 text-[11px] font-medium ${stockTone}`}>
                        {formatStockLabel(p.stock_status)}
                      </span>
                    </td>
                    <td className="px-3.5 py-2.5 text-right tabular-nums text-[var(--text-secondary)]">
                      {p.rating !== null ? `${p.rating.toFixed(1)} (${p.review_count})` : `— (${p.review_count})`}
                    </td>
                    <td className="px-3.5 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Link
                          to={`/admin/products/${encodeURIComponent(p.product_id)}/edit`}
                          className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] inline-flex items-center gap-1"
                        >
                          <Pencil className="h-3 w-3" aria-hidden="true" />
                          Edit
                        </Link>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(p)}
                          aria-label={`Archive ${p.product_id}`}
                          className="rounded-lg border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-1 text-[11px] font-medium text-[var(--danger)] hover:opacity-85 inline-flex items-center gap-1"
                        >
                          <Trash2 className="h-3 w-3" aria-hidden="true" />
                          Remove
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
        <span>
          Page {page} of {totalPages} ({total.toLocaleString("en-IN")} total)
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" /> Prev
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 disabled:opacity-40"
          >
            Next <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={`Remove ${deleteTarget?.product_id ?? ""} from Sandbox?`}
        description="The product will be removed from active SQLite, FTS5, and FAISS indexes immediately so it cannot appear in new recommendations. A tombstone & audit snapshot are kept for history."
        confirmLabel="Remove from Sandbox"
        busy={deleteMut.isPending}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) deleteMut.mutate(deleteTarget.product_id);
        }}
      />
    </div>
  );
}
