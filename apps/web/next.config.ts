import type { NextConfig } from "next";

// The browser only ever talks to this origin; /api is proxied to FastAPI so that
// HTTP-only session cookies stay same-site. No provider or runner secrets exist here.
const API = process.env.API_INTERNAL_URL || "http://127.0.0.1:8100";

const config: NextConfig = {
  compress: false, // keep server-sent events unbuffered through the proxy
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};
export default config;
