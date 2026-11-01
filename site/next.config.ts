import type { NextConfig } from "next";
import path from "node:path";

// Static export: the marketing site is plain files served by Caddy at investrejo.com.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: { root: path.resolve(__dirname) },
};

export default nextConfig;
