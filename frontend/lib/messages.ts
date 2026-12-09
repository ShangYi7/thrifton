export const messages = {
  brand: "ThriftOn", workspace: "賣家工作台", pageTitle: "商品照片整理",
  intro: "讓下一位主人看清楚衣服的每個細節。", step: "照片整理", local: "本機示範",
  uploadTitle: "上傳一件衣服的照片", uploadHint: "平鋪或掛起衣服，讓袖口和下襬完整入鏡。",
  fileLabel: "選擇商品照片", formats: "JPEG、PNG 或 WebP，上限 15 MB", submit: "整理照片", busy: "正在整理照片…",
  before: "原始照片", after: "整理後", beforeEmpty: "選擇照片後，原圖會顯示在這裡。",
  afterEmpty: "去除背景、裁切與補白後的照片會顯示在這裡。", noGarment: "找不到可整理的衣服，請換一張照片。",
  report: "照片品質", reportEmpty: "整理完成後，查看清晰度、解析度與衣服範圍。",
  reportReady: "照片通過檢查", reportRetake: "建議重拍後再使用", download: "下載整理後的照片",
  pass: "通過", warn: "留意", fail: "重拍", score: "分", dimensions: "輸出尺寸", size: "檔案大小",
  privacy: "照片僅供本機整理，不會送往試穿服務。", advice: "英文拍攝建議",
  uploadTooLarge: "照片超過 15 MB，請選擇較小的檔案。", unsupported: "請選擇 JPEG、PNG 或 WebP 圖片。",
  cleanupFailed: "照片整理失敗。請確認後端已啟動，或換一張照片後重試。",
  invalidResponse: "收到無法讀取的整理結果，請稍後再試。",
  timeout: "整理時間超過兩分鐘，請稍後重試。", unknown: "暫時無法整理，請稍後重試。",
  labels: { blur: "清晰度", resolution: "解析度", coverage: "衣服佔比", framing: "完整入鏡", single_garment: "單件衣服" },
} as const;

/** 用固定訊息表呈現錯誤，避免把任意上游內容顯示給使用者。 */
export function errorMessage(error: unknown): string {
  const code = error instanceof Error ? error.message : "unknown";
  switch (code) {
    case "uploadTooLarge": return messages.uploadTooLarge;
    case "cleanupFailed": return messages.cleanupFailed;
    case "invalidResponse": return messages.invalidResponse;
    default: return messages.unknown;
  }
}
