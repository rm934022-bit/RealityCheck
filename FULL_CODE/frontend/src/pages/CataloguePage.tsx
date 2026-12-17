import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, LayoutGrid, List, Search, X } from "lucide-react";
import { api } from "@/api/client";
import type { StockStatus } from "@/api/types";
import { ProductCard } from "@/components/ProductCard";
import { useUIStore } from "@/store/useUIStore";

const PAGE_SIZE = 24;

export default function CataloguePage() {
  const { catalogueMode } = useUIStore();
  const [searchParams, setSearchParams] = useSearchParams();

  const [searchInput, setSearchInput] = useState(searchParams.get("q") || "");
  const [debouncedSearch, setDebouncedSearch] = useState(searchParams.get("q") || "");
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");

  const category = searchParams.get("category") || "";
  const subCategory = searchParams.get("sub_category") || "";
  const brand = searchParams.get("brand") || "";
  const minPrice = searchParams.get("min_price") || "";
  const maxPrice = searchParams.get("max_price") || "";
  const stockStatus = (searchParams.get("stock_status") || "") as StockStatus | "";
  const minRating = searchParams.get("min_rating") || "";
  const sortBy = (searchParams.get("sort_by") || "product_id") as
    | "product_id"
    | "price_inr"
    | "mrp_inr"
    | "rating"
    | "review_count"
    | "title";
  const sortDir = (searchParams.get("sort_dir") || "asc") as "asc" | "desc";
  const page = Math.max(1, Number(searchParams.get("page") || "1") || 1);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  const updateParam = (key: string, val: string) => {
    const next = new URLSearchParams(searchParams);
    if (val) next.set(key, val);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    if (key === "category") next.delete("sub_category");
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => {
    setSearchInput("");
    setDebouncedSearch("");
    setSearchParams({}, { replace: true });
  };

  const categoriesQ = useQuery({
    queryKey: ["categories", catalogueMode],
    queryFn: ({ signal }) => api.getCategories(signal),
  });

  const activeCategoryObj = categoriesQ.data?.categories.find((c) => c.category === category);

  const listQ = useQuery({
    queryKey: [
      "catalogue-list",
      catalogueMode,
      page,
      category,
      subCategory,
      brand,
      minPrice,
      maxPrice,
      stockStatus,
      minRating,
      sortBy,
      sortDir,
    ],
    queryFn: ({ signal }) =>
      api.listProducts(
        {
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
          category: category || undefined,
          sub_category: subCategory || undefined,
          brand: brand || undefined,
          min_price: minPrice ? Number(minPrice) : undefined,
          max_price: maxPrice ? Number(maxPrice) : undefined,
          stock_status: stockStatus || undefined,
          min_rating: minRating ? Number(minRating) : undefined,
          sort_by: sortBy,
          sort_dir: sortDir,
        },
        signal,
      ),
    enabled: !debouncedSearch,
  });

  const searchQ = useQuery({
    queryKey: ["catalogue-search", catalogueMode, debouncedSearch, category, subCategory, brand, minPrice, maxPrice, stockStatus],
    queryFn: ({ signal }) =>
      api.searchProductsHybrid(
        {
          query: debouncedSearch,
          limit: 24,
          constraints: {
            category: category || null,
            sub_category: subCategory || null,
            brand: brand || null,
            min_price_inr: minPrice ? Number(minPrice) : null,
            max_price_inr: maxPrice ? Number(maxPrice) : null,
            stock_statuses: stockStatus ? [stockStatus] : [],
          },
        },
        signal,
      ),
    enabled: Boolean(debouncedSearch),
  });

  const products = debouncedSearch
    ? (searchQ.data?.ranked_candidates.map((c) => c.product) ?? [])
    : (listQ.data?.items ?? []);
  const totalCount = debouncedSearch
    ? (searchQ.data?.eligible_candidate_count ?? products.length)
    : (listQ.data?.pagination.total ?? 0);
  const isLoading = debouncedSearch ? searchQ.isLoading : listQ.isLoading;
  const isError = debouncedSearch ? searchQ.isError : listQ.isError;
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  const activeFilterChips: Array<{ key: string; label: string; onClear: () => void }> = [];
  if (debouncedSearch) activeFilterChips.push({ key: "q", label: `Query: "${debouncedSearch}"`, onClear: () => { setSearchInput(""); setDebouncedSearch(""); } });
  if (category) activeFilterChips.push({ key: "category", label: `Category: ${category}`, onClear: () => updateParam("category", "") });
  if (subCategory) activeFilterChips.push({ key: "sub_category", label: `Line: ${subCategory}`, onClear: () => updateParam("sub_category", "") });
  if (brand) activeFilterChips.push({ key: "brand", label: `Brand: ${brand}`, onClear: () => updateParam("brand", "") });
  if (minPrice) activeFilterChips.push({ key: "min_price", label: `Min ₹${minPrice}`, onClear: () => updateParam("min_price", "") });
  if (maxPrice) activeFilterChips.push({ key: "max_price", label: `Max ₹${maxPrice}`, onClear: () => updateParam("max_price", "") });
  if (stockStatus) activeFilterChips.push({ key: "stock_status", label: `Stock: ${stockStatus.replace(/_/g, " ")}`, onClear: () => updateParam("stock_status", "") });
  if (minRating) activeFilterChips.push({ key: "min_rating", label: `Rating ≥ ${minRating}★`, onClear: () => updateParam("min_rating", "") });

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="rc-page-heading text-[var(--text-primary)]">Official Catalogue</h1>
          <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
            {totalCount.toLocaleString("en-IN")} matching products · Read-only authoritative Saffron Retail Group snapshot
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setViewMode("grid")}
            className={`rounded-md border p-2 ${viewMode === "grid" ? "border-[var(--accent)] bg-[var(--bg-secondary)]" : "border-[var(--border)]"}`}
            aria-label="Grid view"
            aria-pressed={viewMode === "grid"}
          >
            <LayoutGrid className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setViewMode("list")}
            className={`rounded-md border p-2 ${viewMode === "list" ? "border-[var(--accent)] bg-[var(--bg-secondary)]" : "border-[var(--border)]"}`}
            aria-label="List view"
            aria-pressed={viewMode === "list"}
          >
            <List className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Filters & Search */}
      <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search SKU, brand, title, or product type…"
              aria-label="Search catalogue"
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] py-2 pl-9 pr-3 text-sm"
            />
          </div>

          <select
            value={category}
            onChange={(e) => updateParam("category", e.target.value)}
            aria-label="Filter by category"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm"
          >
            <option value="">All categories</option>
            {categoriesQ.data?.categories.map((c) => (
              <option key={c.category} value={c.category}>
                {c.category} ({c.product_count})
              </option>
            ))}
          </select>

          <select
            value={subCategory}
            onChange={(e) => updateParam("sub_category", e.target.value)}
            aria-label="Filter by subcategory"
            disabled={!activeCategoryObj}
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm disabled:opacity-50"
          >
            <option value="">All subcategories</option>
            {activeCategoryObj?.sub_categories.map((sc) => (
              <option key={sc.sub_category} value={sc.sub_category}>
                {sc.sub_category} ({sc.product_count})
              </option>
            ))}
          </select>
        </div>

        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <input
            type="text"
            value={brand}
            onChange={(e) => updateParam("brand", e.target.value)}
            placeholder="Brand (exact)"
            aria-label="Filter by brand"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          />
          <input
            type="number"
            min={0}
            value={minPrice}
            onChange={(e) => updateParam("min_price", e.target.value)}
            placeholder="Min ₹"
            aria-label="Minimum price in rupees"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          />
          <input
            type="number"
            min={0}
            value={maxPrice}
            onChange={(e) => updateParam("max_price", e.target.value)}
            placeholder="Max ₹"
            aria-label="Maximum price in rupees"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          />
          <select
            value={stockStatus}
            onChange={(e) => updateParam("stock_status", e.target.value)}
            aria-label="Filter by stock status"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          >
            <option value="">Any stock</option>
            <option value="in_stock">In stock</option>
            <option value="low_stock">Low stock</option>
            <option value="out_of_stock">Out of stock</option>
          </select>
          <select
            value={minRating}
            onChange={(e) => updateParam("min_rating", e.target.value)}
            aria-label="Minimum rating"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          >
            <option value="">Any rating</option>
            <option value="4.5">4.5★ & up</option>
            <option value="4.0">4.0★ & up</option>
            <option value="3.5">3.5★ & up</option>
          </select>
          <select
            value={`${sortBy}:${sortDir}`}
            onChange={(e) => {
              const [sb, sd] = e.target.value.split(":");
              const next = new URLSearchParams(searchParams);
              next.set("sort_by", sb);
              next.set("sort_dir", sd);
              setSearchParams(next, { replace: true });
            }}
            aria-label="Sort products"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-sm"
          >
            <option value="product_id:asc">Product ID (A–Z)</option>
            <option value="price_inr:asc">Price: Low to High</option>
            <option value="price_inr:desc">Price: High to Low</option>
            <option value="rating:desc">Highest Rated</option>
            <option value="review_count:desc">Most Reviewed</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {activeFilterChips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={chip.onClear}
                className="rc-pressable inline-flex items-center gap-1 rounded-full border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
                aria-label={`Remove filter ${chip.label}`}
              >
                {chip.label}
                <X className="h-3 w-3 text-[var(--text-secondary)]" aria-hidden="true" />
              </button>
            ))}
            {activeFilterChips.length > 0 && (
              <button
                type="button"
                onClick={clearFilters}
                className="inline-flex items-center gap-1 px-2 py-0.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                Clear all
              </button>
            )}
          </div>
          {debouncedSearch && (
            <span className="text-[var(--text-secondary)]">
              Hybrid search active (showing top {products.length} ranked matches)
            </span>
          )}
        </div>
      </div>

      {/* Results */}
      {isLoading ? (
        <div
          aria-label="Loading catalogue products"
          className={
            viewMode === "grid"
              ? "grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
              : "flex flex-col gap-3"
          }
        >
          {Array.from({ length: viewMode === "grid" ? 8 : 5 }).map((_, idx) => (
            <div
              key={idx}
              className={`animate-pulse rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 ${
                viewMode === "list" ? "flex items-center gap-4" : "space-y-3"
              }`}
            >
              <div className={viewMode === "list" ? "h-20 w-24 shrink-0 rounded-lg bg-[var(--bg-secondary)]" : "h-28 w-full rounded-lg bg-[var(--bg-secondary)]"} />
              <div className="flex-1 space-y-2">
                <div className="h-3 w-24 rounded bg-[var(--bg-secondary)]" />
                <div className="h-4 w-4/5 rounded bg-[var(--bg-secondary)]" />
                <div className="h-3 w-1/2 rounded bg-[var(--bg-secondary)]" />
              </div>
            </div>
          ))}
        </div>
      ) : isError ? (
        <p className="py-12 text-center text-sm text-[var(--danger)]">
          Failed to load catalogue products. Ensure the FastAPI backend is running.
        </p>
      ) : products.length === 0 ? (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-10 text-center">
          <p className="font-display text-base font-semibold">No matching products found</p>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Try relaxing your budget, stock, or category filters.
          </p>
        </div>
      ) : (
        <div
          className={
            viewMode === "grid"
              ? "grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
              : "flex flex-col gap-3"
          }
        >
          {products.map((p) => (
            <ProductCard key={p.product_id} product={p} layout={viewMode} />
          ))}
        </div>
      )}

      {/* Server-side Pagination */}
      {!debouncedSearch && totalCount > PAGE_SIZE && (
        <div className="flex items-center justify-between border-t border-[var(--border)] pt-4 text-sm">
          <span className="text-[var(--text-secondary)] tabular-nums">
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => updateParam("page", String(page - 1))}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-3 py-1.5 text-xs font-medium disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" /> Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => updateParam("page", String(page + 1))}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-3 py-1.5 text-xs font-medium disabled:opacity-40"
            >
              Next <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
