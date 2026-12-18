import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { StockStatus } from "@/api/types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatInr(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

export function formatStockLabel(status: StockStatus): string {
  switch (status) {
    case "in_stock":
      return "In stock";
    case "low_stock":
      return "Low stock";
    case "out_of_stock":
      return "Out of stock";
  }
}

const ATTRIBUTE_LABELS: Record<string, string> = {
  battery_life_hours: "Battery life",
  bluetooth_version: "Bluetooth version",
  warranty_months: "Warranty",
  stock_status: "Availability",
  price_inr: "Price",
  mrp_inr: "MRP",
  discount_inr: "Savings",
  colour: "Colour",
  color: "Colour",
  material: "Material",
  capacity_ml: "Capacity",
  capacity_l: "Capacity",
  volume_ml: "Volume",
  weight_g: "Weight",
  weight_kg: "Weight",
  wattage_w: "Wattage",
  output_w: "Output power",
  fits_laptop_upto_in: "Laptop compatibility",
  water_resistant: "Water resistance",
  water_resistance: "Water resistance",
  connectivity: "Connectivity",
  charging_port: "Charging port",
  fast_charging: "Fast charging",
  noise_cancellation: "Noise cancellation",
  thickness_mm: "Thickness",
  cord_length_m: "Cord length",
  dimensions: "Dimensions",
  size: "Size",
  fit_type: "Fit",
  sleeve_type: "Sleeve type",
  neck_type: "Neck type",
  fabric_care: "Care instructions",
  gender: "Designed for",
  age_group: "Age group",
  pack_size: "Pack size",
  unit_count: "Unit count",
};

export function formatAttributeLabel(key: string): string {
  const norm = key.trim().toLowerCase();
  if (ATTRIBUTE_LABELS[norm]) return ATTRIBUTE_LABELS[norm];
  return norm
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatAttributeValue(val: unknown, key?: string): string {
  if (val === null || val === undefined || val === "") return "Not specified";
  if (typeof val === "boolean") return val ? "Yes" : "No";
  if (Array.isArray(val)) return val.length ? val.join(", ") : "None";

  const normKey = key?.trim().toLowerCase() ?? "";
  if (normKey === "stock_status" && (val === "in_stock" || val === "low_stock" || val === "out_of_stock")) {
    return formatStockLabel(val);
  }
  if ((normKey === "price_inr" || normKey === "mrp_inr" || normKey === "discount_inr") && typeof val === "number") {
    return formatInr(val);
  }
  if (typeof val === "number") {
    if (normKey === "battery_life_hours") return `${val} hrs`;
    if (normKey === "warranty_months") return val === 0 ? "No brand warranty (0 months)" : `${val} months`;
    if (normKey === "capacity_ml" || normKey === "volume_ml") return `${val} ml`;
    if (normKey === "capacity_l") return `${val} L`;
    if (normKey === "weight_g") return `${val} g`;
    if (normKey === "weight_kg") return `${val} kg`;
    if (normKey === "wattage_w" || normKey === "output_w") return `${val} W`;
    if (normKey === "thickness_mm") return `${val} mm`;
    if (normKey === "cord_length_m") return `${val} m`;
    if (normKey === "fits_laptop_upto_in") return `Up to ${val} in`;
    if (normKey === "bluetooth_version") return `v${val}`;
  }

  return String(val);
}
