import { useState } from "react";
import {
  Briefcase,
  Cpu,
  Footprints,
  Home,
  Package,
  Shirt,
  Sparkles,
} from "lucide-react";

const COLOR_HEX_MAP: Record<string, string> = {
  black: "#1C1C1E",
  blue: "#2563EB",
  navy: "#1E3A5F",
  white: "#F8FAFC",
  cream: "#EDE8D9",
  green: "#14452F",
  olive: "#556B2F",
  grey: "#71717A",
  charcoal: "#3F3F46",
  silver: "#CBD5E1",
  brown: "#6F4E37",
  tan: "#B68D5E",
  khaki: "#B7A683",
  yellow: "#EAB308",
  lime: "#84CC16",
  clear: "#E2E8F0",
};

function getCategoryIcon(category: string) {
  const c = category.toLowerCase();
  if (c.includes("apparel")) return Shirt;
  if (c.includes("footwear")) return Footprints;
  if (c.includes("electronic")) return Cpu;
  if (c.includes("home")) return Home;
  if (c.includes("bag")) return Briefcase;
  if (c.includes("personal")) return Sparkles;
  return Package;
}

interface ProductVisualProps {
  id: string;
  title: string;
  category: string;
  color: string | null;
  material: string | null;
  imageUrl: string | null;
  className?: string;
}

export function ProductVisual({
  id,
  title,
  category,
  color,
  material,
  imageUrl,
  className = "aspect-square",
}: ProductVisualProps) {
  const [imgFailed, setImgFailed] = useState(false);

  if (imageUrl && !imgFailed) {
    return (
      <div className={`relative overflow-hidden bg-[#F3F1EC] ${className}`}>
        <img
          src={imageUrl}
          alt={title}
          loading="lazy"
          onError={() => setImgFailed(true)}
          className="h-full w-full object-cover object-center transition-transform duration-300 group-hover:scale-[1.02]"
        />
      </div>
    );
  }

  const Icon = getCategoryIcon(category);
  const swatchHex = color ? COLOR_HEX_MAP[color.toLowerCase()] || "#A1A1AA" : "#D4D4D8";

  return (
    <div
      className={`relative flex flex-col justify-between bg-[#F3F1EC] p-4 border-b border-[#E5E5E0] ${className}`}
    >
      <div className="flex items-center justify-between text-[11px] font-mono text-[#71717A]">
        <span>{id}</span>
        {color && (
          <span className="inline-flex items-center gap-1.5">
            <span
              className="inline-block h-2.5 w-2.5 rounded-sm border border-black/15"
              style={{ backgroundColor: swatchHex }}
              aria-hidden="true"
            />
            {color}
          </span>
        )}
      </div>

      <div className="flex flex-1 items-center justify-center">
        <Icon className="h-10 w-10 text-[#52525B]" strokeWidth={1.3} aria-hidden="true" />
      </div>

      <div className="flex items-center justify-between text-[11px] text-[#71717A]">
        <span className="truncate">{category}</span>
        {material && <span className="truncate font-medium text-[#52525B]">{material}</span>}
      </div>
    </div>
  );
}
