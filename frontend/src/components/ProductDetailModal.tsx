import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, FileText, MessageSquare, Star, X } from "lucide-react";
import { fetchProductDetail, formatInr } from "../api/client";
import type { ProductDetailResponse } from "../types/api";
import { ProductVisual } from "./ProductVisual";

interface ProductDetailModalProps {
  productId: string | null;
  onClose: () => void;
}

export function ProductDetailModal({ productId, onClose }: ProductDetailModalProps) {
  const navigate = useNavigate();
  const [detail, setDetail] = useState<ProductDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!productId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchProductDetail(productId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [productId]);

  useEffect(() => {
    if (!productId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [productId, onClose]);

  if (!productId) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Verified Product Details"
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-3xl overflow-y-auto bg-[#FAF9F6] border border-[#E5E5E0] rounded-lg shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-[#E5E5E0] bg-[#FAF9F6] px-6 py-4">
          <div className="flex items-center gap-2 text-xs font-mono text-[#52525B]">
            <CheckCircle2 className="h-4 w-4 text-[#14452F]" aria-hidden="true" />
            <span>VERIFIED CATALOGUE RECORD · {productId}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-[#52525B] hover:bg-[#F3F1EC] hover:text-[#18181B]"
            aria-label="Close product details"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-6">
          {loading && <p className="text-sm text-[#52525B]">Loading verified product record...</p>}
          {error && <p className="text-sm text-[#991B1B]">{error}</p>}
          {detail && (
            <div className="space-y-6">
              <div className="grid grid-cols-1 gap-6 md:grid-cols-12">
                <div className="md:col-span-5 border border-[#E5E5E0] rounded-md overflow-hidden bg-white">
                  <ProductVisual
                    id={detail.product.id}
                    title={detail.product.title}
                    category={detail.product.category}
                    color={detail.product.color}
                    material={detail.product.material}
                    imageUrl={detail.product.image_url}
                    className="aspect-square w-full"
                  />
                </div>

                <div className="md:col-span-7 space-y-4">
                  <div>
                    <p className="text-xs uppercase tracking-wider text-[#52525B] font-medium">
                      {detail.product.brand} · {detail.product.category}
                      {detail.product.subcategory ? ` / ${detail.product.subcategory}` : ""}
                    </p>
                    <h2 className="mt-1 text-xl font-semibold text-[#18181B]">
                      {detail.product.title}
                    </h2>
                  </div>

                  <div className="flex flex-wrap items-baseline gap-4 border-y border-[#E5E5E0] py-3">
                    <span className="text-2xl font-semibold text-[#18181B] tabular-nums">
                      {formatInr(detail.product.price_inr)}
                    </span>
                    <span
                      className={`text-xs font-medium px-2 py-0.5 rounded border ${
                        detail.product.in_stock
                          ? "bg-[#EEF4F0] text-[#14452F] border-[#14452F]/20"
                          : "bg-red-50 text-[#991B1B] border-red-200"
                      }`}
                    >
                      {detail.product.in_stock
                        ? `In stock (${detail.product.stock_qty} units)`
                        : "Currently out of stock"}
                    </span>
                    {detail.product.rating !== null && (
                      <span className="inline-flex items-center gap-1 text-xs text-[#52525B] tabular-nums">
                        <Star className="h-3.5 w-3.5 fill-[#18181B] text-[#18181B]" />
                        {detail.product.rating.toFixed(1)} ({detail.product.rating_count} reviews)
                      </span>
                    )}
                  </div>

                  <p className="text-sm leading-relaxed text-[#52525B]">
                    {detail.product.description}
                  </p>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded border border-[#E5E5E0] bg-white px-3 py-2">
                      <span className="text-[#71717A] block">Color</span>
                      <span className="font-medium text-[#18181B]">
                        {detail.product.color || "Not specified"}
                      </span>
                    </div>
                    <div className="rounded border border-[#E5E5E0] bg-white px-3 py-2">
                      <span className="text-[#71717A] block">Material</span>
                      <span className="font-medium text-[#18181B]">
                        {detail.product.material || "Not specified"}
                      </span>
                    </div>
                  </div>

                  {detail.product.size_options.length > 0 && (
                    <div className="space-y-1.5">
                      <span className="text-xs font-medium text-[#52525B]">
                        Verified Size / Variant Options
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {detail.product.size_options.map((s) => (
                          <span
                            key={s}
                            className="rounded border border-[#E5E5E0] bg-white px-2.5 py-1 text-xs font-mono text-[#18181B]"
                          >
                            {s}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="pt-2 flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        navigate(`/assistant?q=${encodeURIComponent(`Tell me about ${detail.product.id}`)}`);
                      }}
                      className="inline-flex items-center gap-2 rounded-md bg-[#14452F] px-4 py-2 text-xs font-medium text-white hover:bg-[#0F3524] transition-colors"
                    >
                      <MessageSquare className="h-3.5 w-3.5" />
                      Ask Assistant about {detail.product.id}
                    </button>
                    <span className="text-[11px] font-mono text-[#71717A]">
                      Source: {detail.product.dataset_source}
                    </span>
                  </div>
                </div>
              </div>

              {Object.keys(detail.product.attributes).length > 0 && (
                <div className="border-t border-[#E5E5E0] pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#52525B] mb-3">
                    Verified Product Specifications
                  </h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {Object.entries(detail.product.attributes).map(([k, v]) => (
                      <div
                        key={k}
                        className="flex items-center justify-between rounded border border-[#E5E5E0] bg-white px-3 py-2 text-xs"
                      >
                        <span className="text-[#71717A] capitalize">{k.replace(/_/g, " ")}</span>
                        <span className="font-mono text-[#18181B]">{String(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {detail.applicable_policies.length > 0 && (
                <div className="border-t border-[#E5E5E0] pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#52525B] mb-3 flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5" />
                    Applicable Store Policies
                  </h3>
                  <div className="space-y-2">
                    {detail.applicable_policies.map((pol) => (
                      <div
                        key={pol.section_id}
                        className="rounded border border-[#E5E5E0] bg-white p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-[#18181B]">{pol.title}</span>
                          <span className="font-mono text-[11px] text-[#14452F]">
                            {pol.section_id}
                          </span>
                        </div>
                        <p className="text-[#52525B] leading-relaxed">{pol.content}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
