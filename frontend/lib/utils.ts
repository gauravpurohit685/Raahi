import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatInr(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const neg = value < 0;
  const formatted = new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(Math.abs(value));
  return `${neg ? "-" : ""}₹${formatted}`;
}

export function formatPct(value: number | null | undefined, decimals = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(decimals)}%`;
}

export const RIDER_COLORS: Record<string, string> = {
  R1: "#0F4C81",
  R2: "#0D7A6F",
  R3: "#D97706",
  R4: "#7C3AED",
  R5: "#DC2626",
  R6: "#059669",
};

export function getRiderColor(riderId: string): string {
  if (RIDER_COLORS[riderId]) return RIDER_COLORS[riderId];
  const palette = ["#0F4C81", "#0D7A6F", "#D97706", "#7C3AED", "#DC2626", "#059669", "#0284C7"];
  const num = parseInt(riderId.replace(/\D/g, ""), 10) || 1;
  return palette[(num - 1) % palette.length];
}
