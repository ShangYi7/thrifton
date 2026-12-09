import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // NOTE: 同源代理讓瀏覽器只接觸本機網站；上游位置由伺服器設定。
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.BACKEND_URL || "http://127.0.0.1:8000"}/:path*`,
      },
    ];
  },
};
export default nextConfig;
