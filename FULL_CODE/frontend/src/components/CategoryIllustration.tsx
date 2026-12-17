import {
  Backpack,
  BookOpen,
  Dumbbell,
  Footprints,
  Gamepad2,
  Headphones,
  Home,
  Shirt,
  Sparkles,
  Zap,
} from "lucide-react";

interface Props {
  category: string;
  className?: string;
  compact?: boolean;
}

export function CategoryIllustration({ category, className = "h-28", compact = false }: Props) {
  const Icon = (() => {
    const low = category.toLowerCase();
    if (low.includes("apparel")) return Shirt;
    if (low.includes("footwear")) return Footprints;
    if (low.includes("electronics")) return Headphones;
    if (low.includes("appliances")) return Zap;
    if (low.includes("home")) return Home;
    if (low.includes("beauty")) return Sparkles;
    if (low.includes("sports")) return Dumbbell;
    if (low.includes("bags") || low.includes("luggage")) return Backpack;
    if (low.includes("toys")) return Gamepad2;
    return BookOpen;
  })();

  return (
    <div
      className={`relative flex items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] ${className}`}
      aria-label={`${category} category illustration`}
    >
      <Icon className={compact ? "h-5 w-5 text-[var(--accent)] stroke-[1.6]" : "h-9 w-9 text-[var(--accent)] stroke-[1.4]"} aria-hidden="true" />
      {!compact && (
        <span className="absolute bottom-1.5 right-2 text-[10px] tracking-wide uppercase text-[var(--text-secondary)]">
          Illustrative
        </span>
      )}
    </div>
  );
}
