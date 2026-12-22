import type { NextConfig } from "next";

if (process.env.NODE_ENV === "production") {
  const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBase) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL is required for Vercel builds.");
  }
  const parsed = new URL(apiBase);
  if (
    parsed.protocol !== "https:" ||
    !parsed.hostname ||
    ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname) ||
    parsed.username ||
    parsed.password ||
    parsed.pathname !== "/" ||
    parsed.search ||
    parsed.hash
  ) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL must be an HTTPS origin without a path.");
  }
}

const nextConfig: NextConfig = {
  reactStrictMode: true,
  distDir: process.env.NEXT_DIST_DIR || ".next",
};

export default nextConfig;
