import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  async redirects() {
    return [
      { source: "/analyze", destination: "/chat", permanent: false },
      { source: "/history", destination: "/chat", permanent: false },
    ];
  },
};

export default nextConfig;
