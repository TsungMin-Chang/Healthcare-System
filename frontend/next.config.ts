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
  // Forward /api/* (and /health) to the FastAPI backend, so the browser never hits CORS.
  // Default: the team's local backend (docker-compose.aura.yml, plain HTTP on 127.0.0.1:8001).
  // A hosted backend later: set BACKEND_URL=https://... in .env.local and restart `npm run dev`.
  async rewrites() {
    const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8001";
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/health", destination: `${backend}/health` },
    ];
  },
};

export default nextConfig;
