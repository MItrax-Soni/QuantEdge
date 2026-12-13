import type { NextConfig } from "next";

// The browser only ever talks to this Next.js origin. /api/v1/* is proxied to the FastAPI service, so the
// httpOnly session cookie stays first-party and no API origin/secret is exposed to client code.
// Accepts a full URL or a bare host:port (e.g. a Render private-network `hostport` reference).
const rawApiUrl = (process.env.API_INTERNAL_URL ?? "http://localhost:8010").replace(/\/+$/, "");
const API_INTERNAL_URL = /^https?:\/\//.test(rawApiUrl) ? rawApiUrl : `http://${rawApiUrl}`;

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API_INTERNAL_URL}/api/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
