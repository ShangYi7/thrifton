import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Docker 建置時開啟 standalone 輸出以縮減映像大小，本機開發維持預設不影響 npm run start。
  ...(process.env.NEXT_OUTPUT_STANDALONE === "true"
    ? { output: "standalone" as const }
    : {}),
  experimental: {
    // Live 試穿最長需輪詢至 180 秒、CPU 首次載入 u2net 亦可能超過預設 30 秒代理逾時。
    proxyTimeout: 240_000,
  },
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
