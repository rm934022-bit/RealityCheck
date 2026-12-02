import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { fetchProducts } from "../api/client";
import { ProductCard } from "../components/ProductCard";
import { ProductDetailModal } from "../components/ProductDetailModal";
import type { CatalogueFacets, ProductRecord } from "../types/api";

export function CataloguePage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [q, setQ] = useState(searchParams.get("q") || "");
  const [category, setCategory] = useState(searchParams.get("category") || "");
  const [minPrice, setMinPrice] = useState(searchParams.get("min_price") || "");
  const [maxPrice, setMaxPrice] = useState(searchParams.get("max_price") || "");
  const [inStock, setInStock] = useState(searchParams.get("in_stock") || "");
  const [color, setColor] = useState(searchParams.get("color") || "");
  const [material, setMaterial] = useState(searchParams.get("material") || "");
  const [brand, setBrand] = useState(searchParams.get("brand") || "");
  const [size, setSize] = useState(searchParams.get("size") || "");
  const [minRating, setMinRating] = useState(searchParams.get("min_rating") || "");
  const [sort, setSort] = useState(searchParams.get("sort") || "featured");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<ProductRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [facets, setFacets] = useState<CatalogueFacets | null>(null);
  const [loading, setLoading] = useState(true);
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);
  const [selectedProductId, setSelectedProductId] = useState<string | null>(null);

  const pageSize = 18;

  useEffect(() => {
    const nextCat = searchParams.get("category") || "";
    const nextQ = searchParams.get("q") || "";
    if (nextCat !== category) setCategory(nextCat);
    if (nextQ !== q) setQ(nextQ);
    // Sync initial URL query param navigation cleanly
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetchProducts({
      q: q.trim() || undefined,
      category: category || undefined,
      min_price: minPrice ? Number(minPrice) : undefined,
      max_price: maxPrice ? Number(maxPrice) : undefined,
      in_stock: inStock === "true" ? true : inStock === "false" ? false : undefined,
      color: color || undefined,
      material: material || undefined,
      brand: brand || undefined,
      size: size.trim() || undefined,
      min_rating: minRating ? Number(minRating) : undefined,
      sort,
      page,
      page_size: pageSize,
    })
      .then((res) => {
        if (cancelled) return;
        setItems(res.items);
        setTotal(res.total);
        setFacets(res.facets);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [q, category, minPrice, maxPrice, inStock, color, material, brand, size, minRating, sort, page]);

  const clearAll = () => {
    setQ("");
    setCategory("");
    setMinPrice("");
    setMaxPrice("");
    setInStock("");
    setColor("");
    setMaterial("");
    setBrand("");
    setSize("");
    setMinRating("");
    setSort("featured");
    setPage(1);
    setSearchParams({});
  };

  const hasFilters = Boolean(
    q || category || minPrice || maxPrice || inStock || color || material || brand || size || minRating
  );

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const filterPanel = (
    <div className="space-y-5 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold uppercase tracking-wider text-[#52525B]">Filters</span>
        {hasFilters && (
          <button
            type="button"
            onClick={clearAll}
            className="text-xs font-medium text-[#14452F] hover:underline"
          >
            Clear all
          </button>
        )}
      </div>

      {/* Category */}
      <div className="space-y-1.5">
        <label htmlFor="filter-category" className="block font-medium text-[#18181B]">
          Category
        </label>
        <select
          id="filter-category"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">All Categories</option>
          {facets?.categories.map((c) => (
            <option key={c.name} value={c.name}>
              {c.name} ({c.count})
            </option>
          ))}
        </select>
      </div>

      {/* Price Range */}
      <div className="space-y-1.5">
        <span className="block font-medium text-[#18181B]">Price Range (INR ₹)</span>
        <div className="grid grid-cols-2 gap-2">
          <input
            type="number"
            min={0}
            value={minPrice}
            onChange={(e) => {
              setMinPrice(e.target.value);
              setPage(1);
            }}
            placeholder={facets ? `Min ₹${facets.min_price_inr}` : "Min"}
            aria-label="Minimum price INR"
            className="w-full rounded-md border border-[#E5E5E0] bg-white px-2.5 py-2 text-xs tabular-nums"
          />
          <input
            type="number"
            min={0}
            value={maxPrice}
            onChange={(e) => {
              setMaxPrice(e.target.value);
              setPage(1);
            }}
            placeholder={facets ? `Max ₹${facets.max_price_inr}` : "Max"}
            aria-label="Maximum price INR"
            className="w-full rounded-md border border-[#E5E5E0] bg-white px-2.5 py-2 text-xs tabular-nums"
          />
        </div>
      </div>

      {/* Availability */}
      <div className="space-y-1.5">
        <label htmlFor="filter-stock" className="block font-medium text-[#18181B]">
          Availability
        </label>
        <select
          id="filter-stock"
          value={inStock}
          onChange={(e) => {
            setInStock(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">All Stock States</option>
          <option value="true">In Stock Only</option>
          <option value="false">Out of Stock Only</option>
        </select>
      </div>

      {/* Color */}
      <div className="space-y-1.5">
        <label htmlFor="filter-color" className="block font-medium text-[#18181B]">
          Color
        </label>
        <select
          id="filter-color"
          value={color}
          onChange={(e) => {
            setColor(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">All Colors</option>
          {facets?.colors.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>

      {/* Material */}
      <div className="space-y-1.5">
        <label htmlFor="filter-material" className="block font-medium text-[#18181B]">
          Material
        </label>
        <select
          id="filter-material"
          value={material}
          onChange={(e) => {
            setMaterial(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">All Materials</option>
          {facets?.materials.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </div>

      {/* Brand */}
      <div className="space-y-1.5">
        <label htmlFor="filter-brand" className="block font-medium text-[#18181B]">
          Brand
        </label>
        <select
          id="filter-brand"
          value={brand}
          onChange={(e) => {
            setBrand(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">All Brands</option>
          {facets?.brands.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>
      </div>

      {/* Size */}
      <div className="space-y-1.5">
        <label htmlFor="filter-size" className="block font-medium text-[#18181B]">
          Size / Variant
        </label>
        <input
          id="filter-size"
          type="text"
          value={size}
          onChange={(e) => {
            setSize(e.target.value);
            setPage(1);
          }}
          placeholder="e.g. M, UK8, Queen"
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs"
        />
      </div>

      {/* Rating */}
      <div className="space-y-1.5">
        <label htmlFor="filter-rating" className="block font-medium text-[#18181B]">
          Minimum Verified Rating
        </label>
        <select
          id="filter-rating"
          value={minRating}
          onChange={(e) => {
            setMinRating(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
        >
          <option value="">Any Rating</option>
          <option value="4.0">4.0★ and above</option>
          <option value="4.5">4.5★ and above</option>
          <option value="4.7">4.7★ and above</option>
        </select>
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#E5E5E0] pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#18181B]">Product Catalogue</h1>
          <p className="mt-1 text-xs text-[#52525B]">
            Showing verified SQLite inventory records ({total} matching items).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 sm:w-64">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#71717A]"
              aria-hidden="true"
            />
            <input
              type="text"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              placeholder="Search title, SKU, brand..."
              aria-label="Search catalogue"
              className="w-full rounded-md border border-[#E5E5E0] bg-white py-2 pl-8 pr-3 text-xs text-[#18181B]"
            />
          </div>

          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setPage(1);
            }}
            aria-label="Sort products"
            className="rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs text-[#18181B]"
          >
            <option value="featured">Sort: Featured</option>
            <option value="price_asc">Price: Low to High</option>
            <option value="price_desc">Price: High to Low</option>
            <option value="rating_desc">Highest Rated</option>
            <option value="title_asc">Name: A to Z</option>
          </select>

          <button
            type="button"
            onClick={() => setMobileFiltersOpen((v) => !v)}
            className="lg:hidden inline-flex items-center gap-1.5 rounded-md border border-[#E5E5E0] bg-white px-3 py-2 text-xs font-medium text-[#18181B]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Filters
          </button>
        </div>
      </div>

      {mobileFiltersOpen && (
        <div className="lg:hidden rounded-md border border-[#E5E5E0] bg-white p-4">
          <div className="flex justify-end mb-2">
            <button
              type="button"
              onClick={() => setMobileFiltersOpen(false)}
              className="text-xs text-[#52525B] inline-flex items-center gap-1"
            >
              <X className="h-3.5 w-3.5" /> Close
            </button>
          </div>
          {filterPanel}
        </div>
      )}

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <aside className="hidden lg:block lg:col-span-3">
          <div className="sticky top-20 rounded-md border border-[#E5E5E0] bg-white p-5">
            {filterPanel}
          </div>
        </aside>

        <section className="lg:col-span-9 space-y-6">
          {loading ? (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div
                  key={idx}
                  className="h-72 rounded-md border border-[#E5E5E0] bg-white animate-pulse"
                />
              ))}
            </div>
          ) : items.length === 0 ? (
            <div className="rounded-md border border-[#E5E5E0] bg-white p-10 text-center space-y-3">
              <p className="text-sm font-medium text-[#18181B]">
                No verified catalogue items match the selected filters.
              </p>
              <p className="text-xs text-[#71717A]">
                Try broadening your price ceiling or clearing attribute constraints.
              </p>
              <button
                type="button"
                onClick={clearAll}
                className="rounded-md bg-[#14452F] px-4 py-2 text-xs font-medium text-white hover:bg-[#0F3524]"
              >
                Reset Catalogue Filters
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {items.map((product) => (
                <ProductCard
                  key={product.id}
                  product={product}
                  onSelect={setSelectedProductId}
                />
              ))}
            </div>
          )}

          {totalPages > 1 && (
            <div className="flex items-center justify-between border-t border-[#E5E5E0] pt-4 text-xs">
              <span className="text-[#71717A] tabular-nums">
                Page {page} of {totalPages} ({total} items)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded border border-[#E5E5E0] bg-white px-3 py-1.5 text-[#18181B] disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="rounded border border-[#E5E5E0] bg-white px-3 py-1.5 text-[#18181B] disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </section>
      </div>

      <ProductDetailModal
        productId={selectedProductId}
        onClose={() => setSelectedProductId(null)}
      />
    </div>
  );
}
