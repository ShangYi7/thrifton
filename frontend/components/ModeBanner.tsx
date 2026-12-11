"use client";

import { useEffect, useState } from "react";
import { healthSchema, quotaSchema, request } from "../lib/api";

/**
 * 頂部公告列狀態標籤：依後端實際模式與剩餘額度顯示，避免正式環境誤標為 mock。
 */
export function ModeBanner() {
  const [label, setLabel] = useState("PRE-FLIGHT CHECK & TRY-ON DEMO");

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      request("/health", healthSchema, { signal: controller.signal }),
      request("/quota", quotaSchema, { signal: controller.signal }),
    ])
      .then(([health, quota]) => {
        if (controller.signal.aborted) return;
        if (health.clothsy_mode === "live") {
          const left = Math.max(0, quota.total_limit - quota.total_used);
          setLabel(
            left > 0
              ? `LIVE TRY-ON · ${left} / ${quota.total_limit} CREDITS LEFT`
              : "LIVE CREDITS USED · RECORDED SHOWCASE AVAILABLE",
          );
        } else {
          setLabel("MOCK MODE / NO REAL AI FITTING");
        }
      })
      .catch(() => {
        // 連線失敗時保留中性標題，不誤導使用者。
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="announcement">
      CIRCULAR FASHION PRE-FLIGHT DEMO <span>{label}</span>
    </div>
  );
}
