import type { NextConfig } from "next";
import path from "node:path";

const API_INTERNAL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  turbopack: { root: path.resolve(__dirname) },
  output: "standalone",
  // Headless Chromium renders the IC memo PDF on the server (app/theses/[id]/memo/pdf); load it from node_modules.
  serverExternalPackages: ["playwright-core"],
  poweredByHeader: false,
  // The browser only ever talks to this app; /api/* is proxied to the private API with the session cookie.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_INTERNAL}/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        { key: "X-Robots-Tag", value: "noindex, nofollow" },
      ],
    }];
  },
};

export default nextConfig;
