import { useEffect, useState } from "react";

const CATEGORY_SLUGS: Record<string, string> = {
  apparel: "apparel",
  "bags & luggage": "bags-luggage",
  "beauty & personal care": "beauty-personal-care",
  "electronics accessories": "electronics-accessories",
  footwear: "footwear",
  "home & kitchen": "home-kitchen",
  "small appliances": "small-appliances",
  "sports & fitness": "sports-fitness",
  "stationery & office": "stationery-office",
  "toys & games": "toys-games",
};

const SUBCATEGORY_SLUGS: Record<string, string> = {
  "wireless earbuds": "wireless-earbuds",
  "bluetooth speakers": "bluetooth-speakers",
  backpacks: "backpacks",
  "yoga mats": "yoga-mats",
  "hair dryers": "hair-dryers",
  "running shoes": "running-shoes",
};

const DEFAULT_FALLBACK_SRC = "/illustrations/categories/default.svg";

export interface IllustrationResolution {
  primary: string;
  categoryFallback: string;
  defaultFallback: string;
  matchedLevel: "subcategory" | "category" | "fallback";
}

/** Dynamically resolve a local SVG asset path from official category and subcategory fields. */
export function resolveIllustrationAsset(category: string, subCategory?: string): IllustrationResolution {
  const catKey = category.trim().toLowerCase();
  const subKey = (subCategory || "").trim().toLowerCase();

  const catSlug = CATEGORY_SLUGS[catKey];
  const categorySrc = catSlug ? `/illustrations/categories/${catSlug}.svg` : DEFAULT_FALLBACK_SRC;

  const subSlug = subKey ? SUBCATEGORY_SLUGS[subKey] : undefined;
  if (subSlug) {
    return {
      primary: `/illustrations/subcategories/${subSlug}.svg`,
      categoryFallback: categorySrc,
      defaultFallback: DEFAULT_FALLBACK_SRC,
      matchedLevel: "subcategory",
    };
  }

  return {
    primary: categorySrc,
    categoryFallback: DEFAULT_FALLBACK_SRC,
    defaultFallback: DEFAULT_FALLBACK_SRC,
    matchedLevel: catSlug ? "category" : "fallback",
  };
}

interface Props {
  category: string;
  subCategory?: string;
  className?: string;
  compact?: boolean;
  variant?: "card" | "compact" | "detail";
}

export function CategoryIllustration({
  category,
  subCategory,
  className = "h-32",
  compact = false,
  variant,
}: Props) {
  const effectiveVariant = variant ?? (compact ? "compact" : "card");
  const resolved = resolveIllustrationAsset(category, subCategory);
  const candidates = Array.from(
    new Set([resolved.primary, resolved.categoryFallback, resolved.defaultFallback]),
  );
  const [fallbackIdx, setFallbackIdx] = useState<number>(0);

  useEffect(() => {
    setFallbackIdx(0);
  }, [resolved.primary, resolved.categoryFallback]);

  const broken = fallbackIdx >= candidates.length;
  const src = broken ? "" : candidates[fallbackIdx];

  const handleImageError = () => {
    setFallbackIdx((prev) => prev + 1);
  };

  const labelTarget = subCategory ? `${subCategory} (${category})` : category;
  const titleText = `Representative ${labelTarget} illustration — not a verified product photograph`;

  return (
    <figure
      className={`relative overflow-hidden flex items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] select-none ${className}`}
      aria-label={`${labelTarget} representative illustration`}
      title={titleText}
    >
      {broken ? (
        <svg
          viewBox="0 0 160 112"
          width={160}
          height={112}
          fill="none"
          className="h-full w-full p-2.5 text-[var(--accent)]"
          aria-hidden="true"
        >
          <path
            d="M80 26L110 42V72L80 88L50 72V42L80 26Z"
            stroke="currentColor"
            strokeOpacity="0.85"
            strokeWidth="2"
            strokeLinejoin="round"
          />
          <path
            d="M50 42L80 58L110 42M80 58V88"
            stroke="currentColor"
            strokeOpacity="0.65"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
        </svg>
      ) : (
        <img
          src={src}
          alt={`${labelTarget} representative category illustration`}
          width={160}
          height={112}
          loading="lazy"
          decoding="async"
          onError={handleImageError}
          className={`rc-illustration-img h-full w-full object-contain ${
            effectiveVariant === "compact"
              ? "p-1.5 pb-3"
              : effectiveVariant === "detail"
                ? "p-6 pb-8"
                : "p-3 pb-6"
          }`}
        />
      )}

      {effectiveVariant === "compact" ? (
        <figcaption className="pointer-events-none absolute inset-x-0 bottom-0.5 text-center text-[9px] font-medium tracking-wide uppercase text-[var(--text-secondary)]">
          Illustrative
        </figcaption>
      ) : effectiveVariant === "detail" ? (
        <figcaption className="pointer-events-none absolute bottom-2.5 left-3 right-3 flex items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
          <span className="rounded-md border border-[var(--border)] bg-[var(--bg-card)]/90 px-2 py-0.5 font-medium">
            Representative illustration
          </span>
          <span className="hidden sm:inline text-[var(--text-muted)]">Not a product photo</span>
        </figcaption>
      ) : (
        <figcaption className="pointer-events-none absolute bottom-1.5 right-2 rounded border border-[var(--border)]/80 bg-[var(--bg-card)]/85 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-[var(--text-secondary)]">
          Representative illustration
        </figcaption>
      )}
    </figure>
  );
}
