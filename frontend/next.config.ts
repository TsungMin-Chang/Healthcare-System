import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Tailwind v4 loader for Turbopack (added by create-next-app; needed for @import "tw-animate-css" etc.)
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
      },
    },
  },
  // Forward /api/* to the FastAPI backend, so the browser never hits CORS.
  async rewrites() {
    return [{ source: "/api/:path*", destination: "http://localhost:8000/api/:path*" }];
  },
};

export default nextConfig;
