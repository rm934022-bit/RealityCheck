import { Star } from "lucide-react";
import { formatInr } from "../api/client";
import type { ProductRecord } from "../types/api";
import { ProductVisual } from "./ProductVisual";

interface ProductCardProps {
  product: ProductRecord;
  onSelect: (productId: string) => void;
}

export function ProductCard({ product, onSelect }: ProductCardProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(product.id)}
      className="group flex flex-col text-left bg-white border border-[#E5E5E0] rounded-md overflow-hidden transition-colors hover:border-[#18181B]/40"
    >
      <ProductVisual
        id={product.id}
        title={product.title}
        category={product.category}
        color={product.color}
        material={product.material}
        imageUrl={product.image_url}
        className="aspect-[4/3] w-full"
      />

      <div className="flex flex-1 flex-col justify-between p-4 gap-3">
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2 text-[11px] text-[#71717A]">
            <span className="uppercase tracking-wider font-medium text-[#52525B]">
              {product.brand}
            </span>
            <span className="font-mono">{product.id}</span>
          </div>
          <h3 className="text-sm font-medium text-[#18181B] leading-snug line-clamp-2 group-hover:text-[#14452F] transition-colors">
            {product.title}
          </h3>
          <p className="text-xs text-[#71717A] line-clamp-1">
            {[product.color, product.material].filter(Boolean).join(" · ") || product.category}
          </p>
        </div>

        <div className="pt-2 border-t border-[#F3F1EC] flex items-center justify-between gap-2">
          <span className="text-sm font-semibold text-[#18181B] tabular-nums">
            {formatInr(product.price_inr)}
          </span>

          <div className="flex items-center gap-3 text-xs">
            {product.rating !== null && (
              <span className="inline-flex items-center gap-1 text-[#52525B] tabular-nums">
                <Star className="h-3.5 w-3.5 fill-[#18181B] text-[#18181B]" aria-hidden="true" />
                {product.rating.toFixed(1)}
              </span>
            )}
            <span
              className={
                product.in_stock
                  ? "text-[#14452F] font-medium"
                  : "text-[#991B1B] font-medium"
              }
            >
              {product.in_stock ? `In stock (${product.stock_qty})` : "Out of stock"}
            </span>
          </div>
        </div>
      </div>
    </button>
  );
}
